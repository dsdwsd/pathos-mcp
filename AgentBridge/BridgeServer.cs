using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Net;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Threading;
using Pathos;

namespace PathosAgentBridge;

internal sealed class BridgeServer
{
    private readonly object _shell;
    private readonly Inv.Application _invApp;
    private readonly Dispatcher _dispatcher;
    private readonly int _port;
    private HttpListener _listener;
    private CancellationTokenSource _cts;

    private static readonly JsonSerializerOptions JsonOpts = new()
    {
        WriteIndented = false
    };

    public BridgeServer(object shell, Inv.Application invApp, Dispatcher dispatcher, int port)
    {
        _shell = shell;
        _invApp = invApp;
        _dispatcher = dispatcher;
        _port = port;
    }

    public void Start()
    {
        if (_listener != null) return;
        _cts = new CancellationTokenSource();
        _listener = new HttpListener();
        _listener.Prefixes.Add($"http://127.0.0.1:{_port}/");
        _listener.Start();
        Task.Run(() => AcceptLoop(_cts.Token));
    }

    public void Stop()
    {
        try { _cts?.Cancel(); } catch { }
        try { _listener?.Stop(); _listener?.Close(); } catch { }
        _listener = null;
    }

    private async Task AcceptLoop(CancellationToken ct)
    {
        while (!ct.IsCancellationRequested && _listener != null && _listener.IsListening)
        {
            HttpListenerContext ctx;
            try
            {
                ctx = await _listener.GetContextAsync().ConfigureAwait(false);
            }
            catch
            {
                break;
            }
            _ = Task.Run(() => HandleContext(ctx), ct);
        }
    }

    private async Task HandleContext(HttpListenerContext ctx)
    {
        var req = ctx.Request;
        var res = ctx.Response;
        res.ContentType = "application/json; charset=utf-8";
        try
        {
            string path = (req.Url?.AbsolutePath ?? "/").TrimEnd('/').ToLowerInvariant();
            if (path == "") path = "/";

            object payload;
            if (req.HttpMethod == "GET" && (path == "/" || path == "/health"))
            {
                payload = await OnUI(() => BuildHealth());
            }
            else if (req.HttpMethod == "GET" && path == "/state")
            {
                int? afterLogId = int.TryParse(req.QueryString["after_log_id"], out int lid) ? lid : null;
                bool fullTiles = req.QueryString["full"] == "1";
                int viewRadius = int.TryParse(req.QueryString["radius"], out int r) ? Math.Clamp(r, 5, 40) : 14;
                payload = await OnUI(() => BuildState(afterLogId, fullTiles, viewRadius));
            }
            else if (req.HttpMethod == "GET" && path == "/ui")
            {
                payload = await OnUI(() => BuildUiSnapshot());
            }
            else if (req.HttpMethod == "POST" && path == "/action")
            {
                using var reader = new StreamReader(req.InputStream, Encoding.UTF8);
                var body = await reader.ReadToEndAsync();
                var json = string.IsNullOrWhiteSpace(body) ? new JsonObject() : JsonNode.Parse(body)?.AsObject() ?? new JsonObject();
                var result = await OnUI(() => ExecuteAction(json));

                int waitMs = json["wait_ms"]?.GetValue<int>() ?? 140;
                bool waitUntilIdle = json["wait_until_idle"]?.GetValue<bool>() ?? false;
                if (waitUntilIdle)
                {
                    await WaitUntilIdleAsync(json["timeout_ms"]?.GetValue<int>() ?? 2500);
                }
                else if (waitMs > 0)
                {
                    await Task.Delay(waitMs);
                }

                int? afterLogId = json["after_log_id"]?.GetValue<int>();
                bool fullTiles = json["full"]?.GetValue<bool>() ?? false;
                int viewRadius = json["radius"]?.GetValue<int>() ?? 14;
                var state = await OnUI(() => BuildState(afterLogId, fullTiles, viewRadius));
                payload = new Dictionary<string, object>
                {
                    ["ok"] = result.ok,
                    ["action_result"] = result.message,
                    ["state"] = state
                };
            }
            else
            {
                res.StatusCode = 404;
                payload = new { ok = false, error = $"Unknown endpoint: {req.HttpMethod} {path}" };
            }

            var bytes = Encoding.UTF8.GetBytes(JsonSerializer.Serialize(payload, JsonOpts));
            await res.OutputStream.WriteAsync(bytes, 0, bytes.Length);
        }
        catch (Exception ex)
        {
            AgentBridgeExpansion.LogBridge("HTTP error: " + ex);
            res.StatusCode = 500;
            var bytes = Encoding.UTF8.GetBytes(JsonSerializer.Serialize(new { ok = false, error = ex.Message, stack = ex.StackTrace }, JsonOpts));
            try { await res.OutputStream.WriteAsync(bytes, 0, bytes.Length); } catch { }
        }
        finally
        {
            try { res.OutputStream.Close(); } catch { }
        }
    }

    private Task<T> OnUI<T>(Func<T> func)
    {
        if (_dispatcher.CheckAccess())
            return Task.FromResult(func());
        return _dispatcher.InvokeAsync(func).Task;
    }

    private async Task WaitUntilIdleAsync(int timeoutMs)
    {
        var sw = System.Diagnostics.Stopwatch.StartNew();
        await Task.Delay(80);
        while (sw.ElapsedMilliseconds < timeoutMs)
        {
            bool busy = await OnUI(() =>
            {
                var arena = Refl.Get(_shell, "ArenaSurface");
                bool isRunning = arena != null && (bool)Refl.Get(arena, "IsRunning");
                if (!isRunning) return false;
                var stage = GetPrimeStage(arena);
                if (stage == null) return false;
                var player = Refl.Get<Player>(stage, "Player");
                var engine = Refl.Get(_shell, "Engine");
                if (player?.Prime?.Character == null || engine == null) return false;
                var adv = Refl.Get<Adventure>(engine, "Adventure");
                if (adv == null) return false;
                var clock = adv.Clock;
                bool charBusy = player.Prime.Character.Activity.IsBusy(clock);
                bool hasCmd = player.Prime.Character.Decision.HasCommand();
                bool hasTarget = player.Prime.Target.IsSet;
                return charBusy || hasCmd || hasTarget;
            });
            if (!busy) break;
            await Task.Delay(60);
        }
        await Task.Delay(50);
    }

    private object GetPrimeStage(object arena)
    {
        if (arena == null) return null;
        var stages = (Refl.Get(arena, "Stages") ?? Refl.Get(arena, "StageList")) as IEnumerable;
        return stages?.Cast<object>().FirstOrDefault();
    }

    private string DetectScreenName()
    {
        var arena = Refl.Get(_shell, "ArenaSurface");
        if (arena != null && (bool)Refl.Get(arena, "IsRunning"))
            return "arena";
        var activeSurface = _invApp?.Window?.ActiveSurface;
        if (activeSurface == null) return "unknown";
        foreach (var sname in new[] { "LaunchSurface", "IntroductionSurface", "ConclusionSurface", "StudioSurface", "HelpSurface", "DiagnosticsSurface", "AboutSurface", "AnnouncementSurface", "FameSurface" })
        {
            var sobj = Refl.Get(_shell, sname);
            if (sobj != null && ReferenceEquals(Refl.Get(sobj, "Base") ?? sobj, activeSurface))
                return sname.Replace("Surface", "").ToLowerInvariant();
        }
        return "other";
    }

    private static (string seed, int? seedCode) ReadSeedInfo(object adventure)
    {
        if (adventure == null) return (null, null);
        var seedObj = Refl.Get(adventure, "Seed");
        if (seedObj == null) return (null, null);
        string seed = Refl.Call(seedObj, "AsText") as string;
        int? seedCode = Refl.Get(seedObj, "Code") as int?;
        return (seed, seedCode);
    }

    private object BuildHealth()
    {
        var arena = Refl.Get(_shell, "ArenaSurface");
        bool isRunning = arena != null && (bool)Refl.Get(arena, "IsRunning");
        var game = Refl.Get(_shell, "Game");
        var engine = Refl.Get(_shell, "Engine");
        var adv = Refl.Get(engine, "Adventure");
        var (seedText, seedCode) = ReadSeedInfo(adv);
        return new
        {
            ok = true,
            version = EngineVersion.Text,
            game_version = Refl.Get(game, "Version"),
            screen = DetectScreenName(),
            arena_running = isRunning,
            seed = seedText,
            seed_code = seedCode,
            port = _port
        };
    }

    private object BuildUiSnapshot()
    {
        var btns = Refl.CollectVisibleWpfButtons();
        var texts = Refl.CollectVisibleTexts();
        return new
        {
            screen = DetectScreenName(),
            buttons = btns.Select((b, idx) => new
            {
                index = idx,
                text = b.Text,
                x = Math.Round(b.Bounds.X, 1),
                y = Math.Round(b.Bounds.Y, 1),
                w = Math.Round(b.Bounds.Width, 1),
                h = Math.Round(b.Bounds.Height, 1)
            }).ToList(),
            texts
        };
    }

    private object BuildState(int? afterLogId, bool fullTiles, int viewRadius)
    {
        var screen = DetectScreenName();
        var ui = BuildUiSnapshot();

        var arena = Refl.Get(_shell, "ArenaSurface");
        bool arenaRunning = arena != null && (bool)Refl.Get(arena, "IsRunning");
        if (!arenaRunning)
        {
            var game = Refl.Get(_shell, "Game");
            var engineNotRunning = Refl.Get(_shell, "Engine");
            var advNotRunning = Refl.Get(engineNotRunning, "Adventure");
            var (seedTextNotRunning, seedCodeNotRunning) = ReadSeedInfo(advNotRunning);
            var heroes = (Refl.Call(_shell, "ResolveHeroArray") as IEnumerable)?.Cast<Hero>()
                .Select(h => new { name = h.Name, race = h.Entity?.Name, cls = h.Class?.Name })
                .ToList();
            return new
            {
                screen,
                arena_running = false,
                seed = seedTextNotRunning,
                seed_code = seedCodeNotRunning,
                heroes,
                ui
            };
        }

        var stage = GetPrimeStage(arena);
        var player = Refl.Get<Player>(stage, "Player");
        var actor = player.Prime;
        var ch = actor.Character;
        var engine = Refl.Get(_shell, "Engine");
        var adventure = Refl.Get<Adventure>(engine, "Adventure");
        var (seedText, seedCode) = ReadSeedInfo(adventure);
        var clock = adventure.Clock;
        var sq = ch.Square;
        var map = sq?.Map;

        var scenePanel = Refl.Get(stage, "ScenePanel");
        var sceneSight = scenePanel != null ? Refl.Get(scenePanel, "SceneSight") : null;

        bool IsVisibleSquare(Square s)
        {
            if (s == null || sceneSight == null) return false;
            return !(bool)Refl.Call(sceneSight, "IsObscured", s);
        }

        var mem = map != null ? player.GetMemory(map) : null;
        var visibleEntities = new List<object>();
        var visibleItems = new List<object>();
        var visibleFeatures = new List<object>();
        var exploredTiles = fullTiles ? new List<object>() : null;
        int exploredNonEmptyCount = 0;
        int exploredWalkableCount = 0;

        string asciiMap = "";
        int asciiMinX = 0, asciiMinY = 0;

        if (map != null && sq != null && mem != null)
        {
            int w = map.Region.Width;
            int h = map.Region.Height;
            int minX = Math.Max(0, sq.X - viewRadius);
            int maxX = Math.Min(w - 1, sq.X + viewRadius);
            int minY = Math.Max(0, sq.Y - viewRadius);
            int maxY = Math.Min(h - 1, sq.Y + viewRadius);
            asciiMinX = minX;
            asciiMinY = minY;

            var sb = new StringBuilder();
            for (int y = minY; y <= maxY; y++)
            {
                for (int x = minX; x <= maxX; x++)
                {
                    var cell = map[x, y];
                    var loc = mem.GetLocation(cell);
                    bool vis = IsVisibleSquare(cell);
                    char sym = '?';

                    if (loc == null && !vis)
                    {
                        sym = ' ';
                    }
                    else if (x == sq.X && y == sq.Y)
                    {
                        sym = '@';
                    }
                    else if (vis && cell.Character != null && !cell.Character.Deceased)
                    {
                        bool hostile = (bool)Refl.Call(engine, "IsHostile", ch, cell.Character);
                        sym = hostile ? 'M' : 'N';
                    }
                    else if (vis && cell.Passage != null)
                    {
                        var trav = cell.Passage.Portal?.Traversal.ToString() ?? "";
                        sym = (trav.Contains("Descend", StringComparison.OrdinalIgnoreCase) || trav.Contains("Down", StringComparison.OrdinalIgnoreCase)) ? '>' :
                              (trav.Contains("Ascend", StringComparison.OrdinalIgnoreCase) || trav.Contains("Up", StringComparison.OrdinalIgnoreCase)) ? '<' : 'O';
                    }
                    else if (vis && cell.Door != null && !cell.Door.Secret)
                    {
                        sym = (cell.Door.State == DoorState.Open || cell.Door.State == DoorState.Broken) ? '/' : '+';
                    }
                    else if (vis && cell.Door != null && cell.Door.Secret)
                    {
                        sym = '#';
                    }
                    else if (vis && cell.Trap != null && cell.Trap.Revealed)
                    {
                        sym = '^';
                    }
                    else if (vis && cell.Fixture != null)
                    {
                        sym = '_';
                    }
                    else if (vis && cell.Stash != null && cell.GetAssets().Any())
                    {
                        sym = '$';
                    }
                    else if (vis && cell.Boulder != null)
                    {
                        sym = '0';
                    }
                    else if ((vis && cell.Wall != null) || (loc?.Wall != null))
                    {
                        sym = '#';
                    }
                    else if (loc?.Door != null && (cell.Door == null || !cell.Door.Secret))
                    {
                        sym = '+';
                    }
                    else if (loc?.Passage != null)
                    {
                        var trav = cell.Passage?.Portal?.Traversal.ToString() ?? "";
                        sym = (trav.Contains("Descend", StringComparison.OrdinalIgnoreCase) || trav.Contains("Down", StringComparison.OrdinalIgnoreCase)) ? '>' :
                              (trav.Contains("Ascend", StringComparison.OrdinalIgnoreCase) || trav.Contains("Up", StringComparison.OrdinalIgnoreCase)) ? '<' : 'O';
                    }
                    else if (loc?.Floor != null || (vis && cell.Floor != null))
                    {
                        sym = '.';
                    }
                    sb.Append(sym);
                }
                if (y < maxY) sb.Append('\n');
            }
            asciiMap = sb.ToString();

            foreach (var loc in mem.GetLocations())
            {
                var s = loc.Square;
                bool vis = IsVisibleSquare(s);
                int dist = sq.AsRange(s);

                if (vis && s.Character != null && s.Character != ch && !s.Character.Deceased)
                {
                    bool hostile = (bool)Refl.Call(engine, "IsHostile", ch, s.Character);
                    bool allied = (bool)Refl.Call(engine, "IsActorAllied", s.Character);
                    var hazards = CollectEntityHazards(s.Character);
                    var ent = Refl.Call(s.Character, "GetEntity") as Entity ?? s.Character.Entity;
                    bool isAnimated = Refl.Call(s.Character, "IsAnimated") is bool ia && ia;
                    int? entDef = null, entDefP = null, entDefS = null, entDefB = null, entAtk = null, entAtkDelay = null;
                    string entDmg = null, entSpd = null;
                    try
                    {
                        entDef = (int)Refl.Call(engine, "GetDefenceClass", s.Character, (DamageType?)null);
                        entDefP = (int)Refl.Call(engine, "GetDefenceClass", s.Character, (DamageType?)DamageType.Pierce);
                        entDefS = (int)Refl.Call(engine, "GetDefenceClass", s.Character, (DamageType?)DamageType.Slash);
                        entDefB = (int)Refl.Call(engine, "GetDefenceClass", s.Character, (DamageType?)DamageType.Bludgeon);
                        entAtk = (int)Refl.Call(engine, "GetMeleeAttackClass", s.Character, (Asset)null);
                        entDmg = Refl.Call(engine, "GetDamageClass", s.Character, true) as string;
                        entSpd = Refl.Call(engine, "GetSpeedClass", s.Character) as string;
                        var ad = Refl.Call(engine, "GetAttackDelay", s.Character);
                        if (ad != null) entAtkDelay = (int)Refl.Call(ad, "GetTurns");
                    }
                    catch { }
                    var res = Refl.Get(s.Character, "Resident");
                    var shrine = Refl.Get(res, "Shrine");
                    string shrineName = Refl.Get(shrine, "Name") as string;
                    var shop = Refl.Get(res, "Shop");
                    bool isShopkeeper = shop != null || (ent?.Name != null && (ent.Name.Contains("shopkeeper") || ent.Name.Contains("merchant")));
                    visibleEntities.Add(new
                    {
                        name = (string)Refl.Call(s.Character, "GetName", actor),
                        entity_key = ent?.Name,
                        kind = ent?.Kind?.Name,
                        diet = ent?.Diet?.Name,
                        level = s.Character.Level,
                        is_unique = ent?.IsUnique ?? false,
                        is_domestic = ent?.IsDomestic ?? false,
                        is_constructed = s.Character.Constructed,
                        is_animated = isAnimated,
                        shrine_name = shrineName,
                        is_shopkeeper = isShopkeeper,
                        x = s.X,
                        y = s.Y,
                        dist,
                        dir = sq.AsDirection(s).ToString(),
                        hostile,
                        allied,
                        neutral = s.Character.Neutral,
                        hp = s.Character.Life.Points,
                        hp_max = s.Character.Life.Total,
                        defence = entDef,
                        defence_pierce = entDefP,
                        defence_slash = entDefS,
                        defence_bludgeon = entDefB,
                        attack_class = entAtk,
                        damage_class = entDmg,
                        speed = entSpd,
                        attack_delay = entAtkDelay,
                        hazards
                    });
                }

                if (vis && s.HasAssets())
                {
                    var items = s.GetAssets().Select((a, idx) =>
                    {
                        bool knownItem = a.Item != null && (a.Item.Appearance == null || (Refl.Call(ch, "IsKnown", a.Item) is bool kn && kn));
                        bool isId = Refl.Call(a, "IsIdentified", ch) is bool iid && iid;
                        var mat = Refl.Call(a, "GetMaterial") as Material;
                        var corpseEnt = a.IsCorpse() && a.Character != null ? (Refl.Call(a.Character, "GetEntity") as Entity ?? a.Character.Entity) : null;
                        return new
                        {
                            index = idx,
                            name = (string)Refl.Call(engine, "Describe", actor, a, true),
                            item_key = knownItem ? a.Item?.Name : null,
                            item_type = a.Item?.Type.ToString(),
                            stock = a.Item?.Stock?.Name,
                            material = mat?.Name,
                            grade = a.Item?.Grade?.Name,
                            quantity = a.Quantity,
                            is_corpse = a.IsCorpse(),
                            corpse_key = corpseEnt?.Name,
                            is_identified = isId,
                            divined = a.Divined,
                            sanctity = a.Divined ? a.Sanctity?.Name : null,
                            replicated = a.Replicated,
                            is_container = a.Container != null,
                            uses = a.Item?.Uses?.Select(u => u.Motion?.PresentName).Where(n => n != null).ToList()
                        };
                    }).ToList();
                    visibleItems.Add(new
                    {
                        x = s.X,
                        y = s.Y,
                        dist,
                        dir = sq.AsDirection(s).ToString(),
                        items
                    });
                }

                bool hasKnownDoor = (s.Door != null && !s.Door.Secret) && (vis || loc.Door != null);
                if ((vis || loc.Door != null || loc.Passage != null || loc.Fixture != null || loc.Trap != null) &&
                    (hasKnownDoor || s.Passage != null || s.Fixture != null || (s.Trap != null && s.Trap.Revealed) || (vis && s.Boulder != null)))
                {
                    if (vis && s.Boulder != null)
                    {
                        visibleFeatures.Add(new
                        {
                            kind = "boulder",
                            x = s.X,
                            y = s.Y,
                            dist,
                            dir = sq.AsDirection(s).ToString(),
                            visible = vis
                        });
                    }
                    if (hasKnownDoor)
                    {
                        visibleFeatures.Add(new
                        {
                            kind = "door",
                            state = s.Door.State.ToString(),
                            x = s.X,
                            y = s.Y,
                            dist,
                            dir = sq.AsDirection(s).ToString(),
                            visible = vis
                        });
                    }
                    if (s.Passage != null)
                    {
                        visibleFeatures.Add(new
                        {
                            kind = "passage",
                            name = s.Passage.Portal?.Name,
                            traversal = s.Passage.Portal?.Traversal.ToString(),
                            x = s.X,
                            y = s.Y,
                            dist,
                            dir = sq.AsDirection(s).ToString(),
                            visible = vis
                        });
                    }
                    if (s.Fixture != null && (vis || loc.Fixture != null))
                    {
                        int? entropy = null;
                        int? entropyLimit = null;
                        try
                        {
                            if (s.Fixture.Surplus != null)
                            {
                                entropy = s.Fixture.Surplus.Entropy.GetUnits();
                                entropyLimit = Entropy.Limit.GetUnits();
                            }
                        }
                        catch { }
                        visibleFeatures.Add(new
                        {
                            kind = "fixture",
                            name = s.Fixture.Feature?.Name,
                            feature_key = s.Fixture.Feature?.Name,
                            sanctity = s.Fixture.Divined ? s.Fixture.Sanctity?.Name : null,
                            entropy,
                            entropy_limit = entropyLimit,
                            x = s.X,
                            y = s.Y,
                            dist,
                            dir = sq.AsDirection(s).ToString(),
                            visible = vis
                        });
                    }
                    if (s.Trap != null && s.Trap.Revealed)
                    {
                        visibleFeatures.Add(new
                        {
                            kind = "trap",
                            name = s.Trap.Device?.Name,
                            device_key = s.Trap.Device?.Name,
                            crushed_by_boulder = s.Trap.Device?.CrushedByBoulder ?? false,
                            x = s.X,
                            y = s.Y,
                            dist,
                            dir = sq.AsDirection(s).ToString(),
                            visible = vis
                        });
                    }
                }

                if (vis || !loc.IsEmpty())
                {
                    exploredNonEmptyCount++;
                    bool isSecretDoor = s.Door != null && s.Door.Secret;
                    bool isFloorTile = !isSecretDoor && (vis ? s.Floor != null : loc.Floor != null);
                    if (isFloorTile)
                        exploredWalkableCount++;

                    if (fullTiles)
                    {
                        exploredTiles!.Add(new
                        {
                            x = s.X,
                            y = s.Y,
                            v = vis,
                            w = isSecretDoor || (vis ? s.Wall != null : loc.Wall != null),
                            f = isFloorTile,
                            b = (vis && s.Boulder != null)
                        });
                    }
                }
            }
        }

        var invList = ch.Inventory.GetCarriedAssets().Select((a, idx) =>
        {
            bool knownItem = a.Item != null && (a.Item.Appearance == null || (Refl.Call(ch, "IsKnown", a.Item) is bool kn && kn));
            bool isId = Refl.Call(a, "IsIdentified", ch) is bool iid && iid;
            var mat = Refl.Call(a, "GetMaterial") as Material;
            var corpseEnt = a.IsCorpse() && a.Character != null ? (Refl.Call(a.Character, "GetEntity") as Entity ?? a.Character.Entity) : null;
            Skill itemSkill = knownItem ? (a.Item?.Weapon?.Skill ?? a.Item?.Armour?.Skill ?? a.Item?.UtilitySkill) : null;
            return new
            {
                index = idx,
                name = (string)Refl.Call(engine, "Describe", actor, a, true),
                item_key = knownItem ? a.Item?.Name : null,
                type = a.Item?.Type.ToString(),
                stock = a.Item?.Stock?.Name,
                material = mat?.Name,
                grade = a.Item?.Grade?.Name,
                skill = itemSkill?.Name,
                skill_category = itemSkill?.Category.ToString(),
                damage_type = knownItem ? a.Item?.Weapon?.DamageType.ToString() : null,
                damage_dice = knownItem && a.Item?.Weapon != null ? a.Item.Weapon.DamageDice.ToString() : null,
                two_handed = knownItem && (a.Item?.Weapon?.TwoHanded ?? false),
                armour_defence = knownItem && a.Item?.Armour != null ? a.Item.Armour.Defence.ToString() : null,
                quantity = a.Quantity,
                appraised = a.Appraised,
                assayed = a.Assayed,
                divined = a.Divined,
                is_identified = isId,
                sanctity = a.Divined ? a.Sanctity?.Name : null,
                enchantment = a.Assayed && a.Enchantment.HasValue ? a.Enchantment.Value.GetRank() : (int?)null,
                charges = a.Appraised && a.Charges != null ? a.Charges.Remaining : (int?)null,
                charges_cap = a.Appraised && a.Charges != null ? a.Charges.Capacity : (int?)null,
                replicated = a.Replicated,
                is_corpse = a.IsCorpse(),
                corpse_key = corpseEnt?.Name,
                is_container = a.Container != null,
                contents = a.Container != null ? a.Container.Stash.GetAssets().Select(ca =>
                {
                    bool cKnown = ca.Item != null && (ca.Item.Appearance == null || (Refl.Call(ch, "IsKnown", ca.Item) is bool ckn && ckn));
                    var cCorpse = ca.IsCorpse() && ca.Character != null ? (Refl.Call(ca.Character, "GetEntity") as Entity ?? ca.Character.Entity) : null;
                    return new
                    {
                        name = (string)Refl.Call(engine, "Describe", actor, ca, true),
                        item_key = cKnown ? ca.Item?.Name : null,
                        corpse_key = cCorpse?.Name,
                        quantity = ca.Quantity,
                        is_identified = Refl.Call(ca, "IsIdentified", ch) is bool cid && cid
                    };
                }).ToList() : null,
                uses = a.Item?.Uses?.Select(u => u.Motion?.PresentName).Where(n => n != null).ToList()
            };
        }).ToList();

        var equipList = ch.Inventory.GetEquipments().Where(e => e.Asset != null).Select(e =>
        {
            var a = e.Asset;
            bool knownItem = a.Item != null && (a.Item.Appearance == null || (Refl.Call(ch, "IsKnown", a.Item) is bool kn && kn));
            var mat = Refl.Call(a, "GetMaterial") as Material;
            Skill itemSkill = a.Item?.Weapon?.Skill ?? a.Item?.Armour?.Skill ?? a.Item?.UtilitySkill;
            return new
            {
                slot = e.Slot.Name,
                name = (string)Refl.Call(engine, "Describe", actor, a, true),
                item_key = knownItem ? a.Item?.Name : null,
                skill = itemSkill?.Name,
                skill_category = itemSkill?.Category.ToString(),
                damage_type = a.Item?.Weapon?.DamageType.ToString(),
                damage_dice = a.Item?.Weapon != null ? a.Item.Weapon.DamageDice.ToString() : null,
                two_handed = a.Item?.Weapon?.TwoHanded ?? false,
                momentum = a.Item?.Weapon?.Momentum ?? false,
                armour_defence = a.Item?.Armour != null ? a.Item.Armour.Defence.ToString() : null,
                material = mat?.Name,
                grade = a.Item?.Grade?.Name,
                divined = a.Divined,
                sanctity = a.Divined ? a.Sanctity?.Name : null,
                enchantment = a.Assayed && a.Enchantment.HasValue ? a.Enchantment.Value.GetRank() : (int?)null,
                replicated = a.Replicated
            };
        }).ToList();

        var spellList = ch.Knowledge.GetLearnedSpells().Select((sp, idx) =>
        {
            string qualName = "unskilled";
            int qualIndex = -1;
            int? manaCost = null;
            int? masteryLevel = null;
            try
            {
                Qualification q = sp.School?.Skill != null ? Refl.Call(ch, "GetQualification", sp.School.Skill) as Qualification : null;
                if (q != null)
                {
                    qualName = q.Name;
                    qualIndex = q.Index;
                }
                var mastery = Refl.Call(ch, "GetMastery", sp);
                if (mastery != null)
                {
                    masteryLevel = Refl.Get(mastery, "Level") as int?;
                    if (Refl.Call(ch, "SpellCost", mastery, q) is int mc) manaCost = mc;
                }
            }
            catch { }
            return new
            {
                index = idx,
                name = sp.Name,
                spell_key = sp.Name,
                level = sp.Level,
                school = sp.School?.Name,
                skill = sp.School?.Skill?.Name,
                qualification = qualName,
                qual_index = qualIndex,
                mastery_level = masteryLevel,
                mana_cost = manaCost,
                purpose = sp.Precept?.Purpose.ToString()
            };
        }).ToList();

        var logs = (afterLogId.HasValue
            ? actor.Log.GetEventsAfter(afterLogId)
            : actor.Log.GetEvents().Take(25).Reverse())
            .Select(e => new { id = e.Id, message = e.Message })
            .ToList();

        bool stageHasOverlays = (bool)Refl.Get(stage, "HasOverlays");
        bool arenaHasOverlays = (bool)Refl.Get(arena, "HasOverlays");

        var activeQueries = new List<string>();
        foreach (var qname in new[] {
            "MenuQuery", "AbortQuery", "SubjectQuery", "MessageQuery",
            "ActionQuery", "AssetQuery", "DirectQuery", "TargetQuery",
            "DialogueQuery", "ServiceQuery", "QuantityQuery", "NamingQuery",
            "InscribingQuery", "ExamineQuery", "HelpQuery", "TradeQuery",
            "StashQuery", "ShareQuery", "EquipQuery", "MasterQuery"
        })
        {
            var qobj = Refl.Get(stage, qname) ?? Refl.Get(arena, qname);
            if (qobj != null)
            {
                var visProp = Refl.Get(qobj, "IsVisible") ?? Refl.Get(qobj, "IsActive");
                if (visProp is bool b && b) activeQueries.Add(qname);
            }
        }

        var panels = new Dictionary<string, bool>();
        foreach (var pname in new[] { "InventoryPanel", "CharacterPanel", "JournalPanel", "MapPanel", "FloorPanel", "CastPanel" })
        {
            var pobj = Refl.Get(stage, pname);
            if (pobj != null && Refl.Get(pobj, "IsVisible") is bool pv)
                panels[pname.Replace("Panel", "").ToLowerInvariant()] = pv;
        }

        bool isModalBlocked = activeQueries.Count > 0 || arenaHasOverlays;

            var stuckObj = Refl.Call(ch, "GetStuck");
            bool isStuck = (bool)Refl.Call(ch, "IsStuck");
            int stuckTries = stuckObj != null && Refl.Get(stuckObj, "Tries") is int stTries ? stTries : 0;

            var interactables = new List<object>();
            if (map != null && sq != null)
            {
                var adjList = new List<Square> { sq };
                foreach (var adj in sq.GetAdjacentSquares()) adjList.Add(adj);
                foreach (var csq in adjList)
                {
                    var acts = new List<string>();
                    if (csq.Character != null && csq.Character != ch && !csq.Character.Deceased)
                    {
                        bool hostile = (bool)Refl.Call(engine, "IsHostile", ch, csq.Character);
                        acts.Add(hostile ? "attack" : "operate_square");
                    }
                    if (csq.Door != null && !csq.Door.Secret)
                    {
                        if (csq.Door.State == DoorState.Closed || csq.Door.State == DoorState.Locked)
                        {
                            acts.Add("open_door");
                            acts.Add("kick_door");
                        }
                        else if (csq.Door.State == DoorState.Open)
                        {
                            acts.Add("close_door");
                        }
                    }
                    if (csq == sq && csq.Passage != null) acts.Add("operate_passage");
                    if (csq.Fixture != null) acts.Add("operate_fixture");
                    if (csq.Trap != null && csq.Trap.Revealed) acts.Add("operate_trap");
                    if (csq.Boulder != null) acts.Add("push_boulder");
                    if (csq == sq && csq.HasAssets())
                    {
                        acts.Add("pickup");
                        acts.Add("operate_asset");
                    }
                    if (acts.Count > 0)
                    {
                        interactables.Add(new
                        {
                            x = csq.X,
                            y = csq.Y,
                            dir = csq == sq ? "Self" : sq.AsDirection(csq).ToString(),
                            actions = acts
                        });
                    }
                }
            }

            var activeEffects = new List<object>();
            try
            {
                if (Refl.Call(ch, "GetTransients") is IEnumerable transients)
                {
                    foreach (var tr in transients)
                    {
                        var prop = Refl.Get(tr, "Property");
                        string propName = Refl.Get(prop, "Name") as string;
                        string rem = null;
                        try { rem = Refl.Call(engine, "TransientRemainingTurns", ch, tr)?.ToString(); } catch { }
                        activeEffects.Add(new
                        {
                            name = propName,
                            remaining = rem
                        });
                    }
                }
            }
            catch { }

            string encName = null;
            bool offbalanced = false;
            try
            {
                var enc = Refl.Call(engine, "GetEncumbrance", ch);
                if (enc != null)
                {
                    encName = Refl.Get(enc, "Name") as string;
                    offbalanced = Refl.Get(enc, "Offbalanced") is bool ob && ob;
                }
            }
            catch { }

            var activePlayerEnt = Refl.Call(ch, "GetEntity") as Entity ?? ch.Entity;
            bool isPolymorphed = Refl.Call(ch, "IsPolymorphed") is bool ipm && ipm;
            bool isWanted = false;
            try { isWanted = Refl.Call(ch, "IsWanted") is bool iw && iw; } catch { }
            object steedInfo = null;
            try
            {
                if (ch.Steed != null && !ch.Steed.Deceased)
                {
                    var steedEnt = Refl.Call(ch.Steed, "GetEntity") as Entity ?? ch.Steed.Entity;
                    steedInfo = new
                    {
                        name = (string)Refl.Call(ch.Steed, "GetName", actor) ?? steedEnt?.Name,
                        entity_key = steedEnt?.Name,
                        hp = ch.Steed.Life?.Points,
                        hp_max = ch.Steed.Life?.Total,
                    };
                }
            }
            catch { }
            int? karmaCap = null;
            try { if (Refl.Call(engine, "KarmaCapacity", ch) is int kc) karmaCap = kc; } catch { }

            var talentsList = new List<string>();
            var resistDict = new Dictionary<string, int>();
            try
            {
                var pset = Refl.Call(engine, "GetPropertySet", ch);
                if (pset != null)
                {
                    var allProps = Refl.Get(Refl.Get(engine, "Manifest"), "Properties");
                    if (Refl.Call(allProps, "GetProperties", pset) is IEnumerable plist)
                    {
                        foreach (var pr in plist)
                        {
                            string pn = Refl.Get(pr, "Name") as string;
                            if (!string.IsNullOrWhiteSpace(pn) && !talentsList.Contains(pn))
                                talentsList.Add(pn);
                        }
                    }
                }
                var allElems = Refl.Get(Refl.Get(engine, "Manifest"), "Elements");
                if (Refl.Get(allElems, "List") is IEnumerable elist)
                {
                    foreach (var el in elist)
                    {
                        if (el is Element elem && Refl.Call(ch, "GetResistancePercent", elem) is int pct && pct != 0)
                        {
                            resistDict[elem.Name] = pct;
                        }
                    }
                }
            }
            catch { }

            var attrDict = new Dictionary<string, object>();
            try
            {
                if (Refl.Call(ch, "GetActiveForm", false) is Form activeForm && activeForm.Abilities != null)
                {
                    foreach (var ab in activeForm.Abilities)
                    {
                        if (ab?.Attribute != null)
                        {
                            attrDict[ab.Attribute.Name] = new { score = ab.Score, mod = ab.GetModifier().GetRank() };
                        }
                    }
                }
            }
            catch { }

            var skillsList = new List<object>();
            try
            {
                if (Refl.Get(ch, "CompetencyList") is IEnumerable comps)
                {
                    foreach (var cobj in comps)
                    {
                        if (cobj is Competency comp && comp.Skill != null)
                        {
                            skillsList.Add(new
                            {
                                skill = comp.Skill.Name,
                                category = comp.Skill.Category.ToString(),
                                qualification = comp.Qualification?.Name ?? "unskilled",
                                qual_index = comp.Qualification?.Index ?? -1,
                                rating = comp.Rating
                            });
                        }
                    }
                }
            }
            catch { }

            object combatInfo = null;
            try
            {
                int skillBonus = (int)Refl.Call(ch, "GetSkillBonus");
                int acMelee = (int)Refl.Call(engine, "GetMeleeAttackClass", ch, (Asset)null);
                int acRanged = (int)Refl.Call(engine, "GetRangedAttackClass", ch, (Asset)null);
                string acStr = Refl.Call(engine, "GetAttackClass", ch) as string;
                string dmgStr = Refl.Call(engine, "GetDamageClass", ch, true) as string;
                int defBase = (int)Refl.Call(engine, "GetDefenceClass", ch, (DamageType?)null);
                int defP = (int)Refl.Call(engine, "GetDefenceClass", ch, (DamageType?)DamageType.Pierce);
                int defS = (int)Refl.Call(engine, "GetDefenceClass", ch, (DamageType?)DamageType.Slash);
                int defB = (int)Refl.Call(engine, "GetDefenceClass", ch, (DamageType?)DamageType.Bludgeon);
                string spdStr = Refl.Call(engine, "GetSpeedClass", ch) as string;
                int atkDelay = (int)Refl.Call(Refl.Call(engine, "GetAttackDelay", ch), "GetTurns");
                int movDelay = (int)Refl.Call(Refl.Call(engine, "GetMoveDelay", ch), "GetTurns");
                bool isDual = (bool)Refl.Call(engine, "IsDualWeapon", ch);

                var pri = Refl.Call(engine, "GetPrimaryWield", ch) as Asset;
                var sec = Refl.Call(engine, "GetSecondaryWield", ch) as Asset;
                Skill priSkill = pri?.Item?.Weapon?.Skill ?? (pri == null ? activePlayerEnt?.Figure?.CombatSkill : null);
                Qualification priQual = priSkill != null ? Refl.Call(ch, "GetQualification", priSkill) as Qualification : null;
                var priDiceObj = Refl.Call(engine, "GetMeleeDamageDice", ch, pri);
                string priDiceStr = priDiceObj?.ToString();
                float? priAvg = priDiceObj is Dice pd ? pd.Average() : null;

                Skill secSkill = sec?.Item?.Weapon?.Skill;
                Qualification secQual = secSkill != null ? Refl.Call(ch, "GetQualification", secSkill) as Qualification : null;
                int? secAc = sec != null ? (int)Refl.Call(engine, "GetMeleeAttackClass", ch, sec) : null;
                var secDiceObj = sec != null ? Refl.Call(engine, "GetMeleeDamageDice", ch, sec) : null;
                string secDiceStr = secDiceObj?.ToString();
                float? secAvg = secDiceObj is Dice sd ? sd.Average() : null;

                combatInfo = new
                {
                    skill_bonus = skillBonus,
                    attack_class_melee = acMelee,
                    attack_class_ranged = acRanged,
                    attack_class_str = acStr,
                    damage_class_str = dmgStr,
                    defence = defBase,
                    defence_pierce = defP,
                    defence_slash = defS,
                    defence_bludgeon = defB,
                    speed = spdStr,
                    attack_delay = atkDelay,
                    move_delay = movDelay,
                    is_dual_wield = isDual,
                    primary_weapon_skill = priSkill?.Name,
                    primary_weapon_qual = priQual?.Name ?? "unskilled",
                    primary_weapon_qual_index = priQual?.Index ?? -1,
                    primary_weapon_two_handed = pri?.Item?.Weapon?.TwoHanded ?? false,
                    primary_weapon_damage_type = pri?.Item?.Weapon?.DamageType.ToString() ?? "Bludgeon",
                    primary_weapon_dice = priDiceStr,
                    primary_weapon_avg = priAvg.HasValue ? Math.Round(priAvg.Value, 2) : (double?)null,
                    offhand_weapon_skill = secSkill?.Name,
                    offhand_weapon_qual = sec != null ? (secQual?.Name ?? "unskilled") : null,
                    offhand_weapon_qual_index = sec != null ? (secQual?.Index ?? -1) : (int?)null,
                    offhand_attack_class = secAc,
                    offhand_weapon_damage_type = sec?.Item?.Weapon?.DamageType.ToString(),
                    offhand_weapon_dice = secDiceStr,
                    offhand_weapon_avg = secAvg.HasValue ? Math.Round(secAvg.Value, 2) : (double?)null
                };
            }
            catch { }

            return new
            {
                screen,
                arena_running = true,
                seed = seedText,
                seed_code = seedCode,
                turn = clock.GetTurns(),
                busy = ch.Activity.IsBusy(clock) || ch.Decision.HasCommand(),
                travelling = actor.Target.IsSet,
                level = new
                {
                    name = map?.Name,
                    index = map?.Level?.Index,
                    branch = map?.Level?.Site?.Name,
                    width = map?.Region.Width ?? 0,
                    height = map?.Region.Height ?? 0,
                    explored_tiles_count = exploredNonEmptyCount,
                    explored_walkable_count = exploredWalkableCount
                },
                player = new
                {
                    name = (string)Refl.Call(ch, "GetName", actor),
                    cls = ch.Class?.Name,
                    race = ch.Entity?.Name,
                    entity_key = activePlayerEnt?.Name,
                    diet = activePlayerEnt?.Diet?.Name,
                    is_polymorphed = isPolymorphed,
                    polymorph_entity = isPolymorphed ? ch.Polymorph?.Entity?.Name : null,
                    level = ch.Level,
                    xp = ch.Experience,
                    hp = ch.Life.Points,
                    hp_max = ch.Life.Total,
                    mp = ch.Mana.Points,
                    mp_max = ch.Mana.Total,
                    nutrition = ch.Nutrition?.Score,
                    appetite = ch.Nutrition?.Appetite?.Name,
                    encumbrance = encName,
                    offbalanced,
                    karma = ch.Karma?.Score,
                    karma_max = karmaCap,
                    standing = ch.Karma?.Standing?.Name,
                    affliction = ch.Affliction?.Name,
                    punishment = ch.Punishment?.Name,
                    wanted = isWanted,
                    steed = steedInfo,
                    effects = activeEffects,
                    properties = talentsList,
                    resistances = resistDict,
                    attributes = attrDict,
                    combat = combatInfo,
                    skills = skillsList,
                    x = sq?.X,
                    y = sq?.Y,
                    stuck = isStuck,
                    stuck_tries = stuckTries,
                    deceased = ch.Deceased,
                    assessment = (string)Refl.Call(engine, "CharacterAssessment", ch)
                },
                interactables,
            map_view = new
            {
                ascii_origin_x = asciiMinX,
                ascii_origin_y = asciiMinY,
                ascii = asciiMap,
                visible_entities = visibleEntities,
                visible_items = visibleItems,
                visible_features = visibleFeatures,
                explored_tiles = exploredTiles
            },
            inventory = invList,
            equipment = equipList,
            spells = spellList,
            logs,
            overlays = new
            {
                is_modal_blocked = isModalBlocked,
                stage_has_overlays = stageHasOverlays,
                arena_has_overlays = arenaHasOverlays,
                active_queries = activeQueries,
                panels
            },
            ui
        };
    }

    private (bool ok, string message) ExecuteAction(JsonObject json)
    {
        string type = (json["type"]?.GetValue<string>() ?? "").Trim().ToLowerInvariant();
        var arena = Refl.Get(_shell, "ArenaSurface");
        bool arenaRunning = arena != null && (bool)Refl.Get(arena, "IsRunning");

        if (type == "ui_click")
        {
            var btns = Refl.CollectVisibleWpfButtons();
            int? idx = json["button_index"]?.GetValue<int>();
            string text = json["text"]?.GetValue<string>();
            Inv.WpfButton targetBtn = null;
            string matchedLabel = null;

            if (idx.HasValue && idx.Value >= 0 && idx.Value < btns.Count)
            {
                targetBtn = btns[idx.Value].Button;
                matchedLabel = btns[idx.Value].Text;
            }
            else if (!string.IsNullOrWhiteSpace(text))
            {
                var found = btns.FirstOrDefault(b => b.Text.Equals(text, StringComparison.OrdinalIgnoreCase));
                if (found.Button == null)
                    found = btns.FirstOrDefault(b => b.Text.Contains(text, StringComparison.OrdinalIgnoreCase));
                targetBtn = found.Button;
                matchedLabel = found.Text;
            }

            if (targetBtn == null)
                return (false, $"Button not found (count={btns.Count})");

            Refl.Call(targetBtn, "OnClick");
            return (true, $"Clicked button '{matchedLabel}'");
        }

        if (type == "start_new_game")
        {
            string heroName = json["hero"]?.GetValue<string>();
            var heroes = (Refl.Call(_shell, "ResolveHeroArray") as IEnumerable)?.Cast<Hero>().ToList() ?? new List<Hero>();
            Hero hero = null;
            if (!string.IsNullOrWhiteSpace(heroName))
            {
                hero = heroes.FirstOrDefault(h => string.Equals(h.Name, heroName, StringComparison.OrdinalIgnoreCase))
                    ?? heroes.FirstOrDefault(h => string.Equals(h.Class?.Name, heroName, StringComparison.OrdinalIgnoreCase))
                    ?? heroes.FirstOrDefault(h => (h.Class?.Name ?? "").Contains(heroName, StringComparison.OrdinalIgnoreCase))
                    ?? heroes.FirstOrDefault(h => h.Name.Contains(heroName, StringComparison.OrdinalIgnoreCase));
            }
            hero ??= heroes.FirstOrDefault();

            if (json.ContainsKey("seed"))
            {
                string rawSeed = json["seed"]?.GetValue<string>();
                string normalizedSeed;
                if (string.IsNullOrWhiteSpace(rawSeed))
                {
                    normalizedSeed = null;
                }
                else
                {
                    string trimmed = rawSeed.Trim();
                    if (trimmed.StartsWith("0x", StringComparison.OrdinalIgnoreCase) && trimmed.Length > 2)
                        normalizedSeed = "#" + trimmed.Substring(2).ToUpperInvariant();
                    else
                        normalizedSeed = trimmed;
                }
                var game = Refl.Get(_shell, "Game");
                var settings = Refl.Get(game, "Settings");
                Refl.Set(settings, "DungeonSeed", normalizedSeed);
                Refl.Call(_shell, "SaveSettings");
            }

            Refl.Call(_shell, "StartNewGame", hero);
            var (startedSeed, _) = ReadSeedInfo(Refl.Get(Refl.Get(_shell, "Engine"), "Adventure"));
            return (true, $"Started new game as {hero?.Name ?? "random"} ({hero?.Class?.Name}, seed={startedSeed ?? "random"})");
        }

        if (type == "continue_game")
        {
            Refl.Call(_shell, "ContinueGame");
            return (true, "Continued game");
        }

        if (!arenaRunning)
            return (false, $"Arena is not running (screen={DetectScreenName()})");

        var stage = GetPrimeStage(arena);
        var player = Refl.Get<Player>(stage, "Player");
        var actor = player.Prime;
        var ch = actor.Character;
        var engine = Refl.Get(_shell, "Engine");

        if (type == "ui_dismiss")
        {
            bool cancelled = (bool)Refl.Call(stage, "CheckCancel");
            if (!cancelled)
                RouteKey(stage, Inv.Key.Escape);
            return (true, "Dismissed/Cancelled");
        }

        if (type == "direct_choose")
        {
            var dq = Refl.Get(stage, "DirectQuery");
            if (dq == null || !(bool)Refl.Get(dq, "IsVisible"))
                return (false, "DirectQuery is not visible");
            var dir = ParseDirection(json);
            Refl.Call(dq, "Choose", dir);
            return (true, $"DirectQuery.Choose {dir}");
        }

        if (type == "target_choose")
        {
            var tq = Refl.Get(stage, "TargetQuery");
            if (tq == null || !(bool)Refl.Get(tq, "IsVisible"))
                return (false, "TargetQuery is not visible");
            int tx = json["x"]!.GetValue<int>();
            int ty = json["y"]!.GetValue<int>();
            var map = ch.Square?.Map;
            if (map == null || !map.IsValid(tx, ty)) return (false, "Invalid coordinates");
            Refl.Call(tq, "Select", map[tx, ty]);
            return (true, $"TargetQuery.Select ({tx},{ty})");
        }

        if (type == "quantity_choose")
        {
            var qq = Refl.Get(stage, "QuantityQuery");
            if (qq == null || !(bool)Refl.Get(qq, "IsVisible"))
                return (false, "QuantityQuery is not visible");
            int amount = json["amount"]?.GetValue<int>() ?? 1;
            Refl.Call(qq, "Clear");
            foreach (char digit in amount.ToString())
            {
                if (digit >= '0' && digit <= '9')
                    Refl.Call(qq, "EnterDigit", digit - '0');
            }
            var btns = Refl.CollectVisibleWpfButtons();
            if (btns.Count > 0) Refl.Call(btns[^1].Button, "OnClick");
            return (true, $"QuantityQuery entered {amount}");
        }

        if (type == "operate_fixture")
        {
            var map = ch.Square?.Map;
            Square targetSq = null;
            if (json["x"] != null && json["y"] != null && map != null)
                targetSq = map[json["x"]!.GetValue<int>(), json["y"]!.GetValue<int>()];
            else if (json["dir"] != null)
                targetSq = ch.Square?.Adjacent(ParseDirection(json));
            else
                targetSq = ch.Square;
            if (targetSq?.Fixture == null) return (false, "No fixture at target square");
            Refl.Call(stage, "OperateFixture", targetSq, false, false, (Motion)null);
            return (true, $"OperateFixture ({targetSq.X},{targetSq.Y})");
        }

        if (type == "operate_trap")
        {
            var map = ch.Square?.Map;
            Square targetSq = null;
            if (json["x"] != null && json["y"] != null && map != null)
                targetSq = map[json["x"]!.GetValue<int>(), json["y"]!.GetValue<int>()];
            else if (json["dir"] != null)
                targetSq = ch.Square?.Adjacent(ParseDirection(json));
            else
                targetSq = ch.Square;
            if (targetSq == null) return (false, "Invalid square");
            Refl.Call(stage, "OperateTrap", targetSq);
            return (true, $"OperateTrap ({targetSq.X},{targetSq.Y})");
        }

        if (type == "operate_passage")
        {
            var passage = ch.Square?.Passage;
            if (passage == null) return (false, "Not standing on a passage/stairs");
            Refl.Call(stage, "OperatePassage", passage.Portal.Traversal);
            return (true, $"OperatePassage {passage.Portal.Traversal}");
        }

        if (type == "command")
        {
            string cmdName = (json["command"]?.GetValue<string>() ?? "").Trim();
            switch (cmdName.ToLowerInvariant())
            {
                case "inventory":
                    Refl.Call(Refl.Get(stage, "InventoryPanel"), "Toggle");
                    return (true, "Toggled InventoryPanel");
                case "character":
                    Refl.Call(Refl.Get(stage, "CharacterPanel"), "Toggle");
                    return (true, "Toggled CharacterPanel");
                case "journal":
                    Refl.Call(Refl.Get(stage, "JournalPanel"), "Toggle");
                    return (true, "Toggled JournalPanel");
                case "map":
                    Refl.Call(Refl.Get(stage, "MapPanel"), "Toggle");
                    return (true, "Toggled MapPanel");
                case "floor":
                    Refl.Call(Refl.Get(stage, "FloorPanel"), "Toggle");
                    return (true, "Toggled FloorPanel");
                case "cast":
                    Refl.Call(Refl.Get(stage, "CastPanel"), "Toggle");
                    return (true, "Toggled CastPanel");
                case "cancel":
                    Refl.Call(stage, "CheckCancel");
                    return (true, "CheckCancel");
                default:
                    if (Enum.TryParse<Inv.Key>(cmdName, ignoreCase: true, out var invKey))
                    {
                        RouteKey(stage, invKey);
                        return (true, $"Routed Key.{invKey}");
                    }
                    return (false, $"Unknown command '{cmdName}'");
            }
        }

        switch (type)
        {
            case "move":
            {
                var dir = ParseDirection(json);
                var next = ch.Square?.Adjacent(dir);
                if (next == null) return (false, "Invalid adjacent square");
                if (next.Character != null && !next.Character.Deceased)
                {
                    if ((bool)Refl.Call(engine, "IsHostile", ch, next.Character))
                    {
                        Refl.Call(ch.Decision, "Attack", dir);
                        return (true, $"Attack {dir}");
                    }
                    var myProps = Refl.Call(engine, "GetPropertySet", ch);
                    var otherProps = Refl.Call(engine, "GetPropertySet", next.Character);
                    if ((bool)Refl.Call(engine, "CanSwap", ch, myProps, next.Character, otherProps))
                    {
                        Refl.Call(ch.Decision, "Swap", dir);
                        return (true, $"Swap {dir}");
                    }
                }
                if ((bool)Refl.Call(ch, "IsStuck"))
                {
                    Refl.Call(ch.Decision, "Struggle");
                    return (true, "Struggle (stuck)");
                }
                if (next.Door != null && !next.Door.Secret && next.Door.State == DoorState.Closed)
                {
                    Refl.Call(ch.Decision, "OpenDoor", dir);
                    return (true, $"OpenDoor {dir}");
                }
                Refl.Call(ch.Decision, "Move", dir);
                return (true, $"Move {dir}");
            }
            case "struggle":
            {
                Refl.Call(ch.Decision, "Struggle");
                return (true, "Struggle");
            }
            case "untrap":
            {
                var dir = json["dir"] != null ? ParseDirection(json) : Direction.Self;
                var targetSq = dir == Direction.Self ? ch.Square : ch.Square?.Adjacent(dir);
                if (targetSq == null) return (false, "Invalid square");
                Refl.Call(ch.Decision, "Untrap", targetSq);
                return (true, $"Untrap {dir}");
            }
            case "attack":
            {
                var dir = ParseDirection(json);
                Refl.Call(ch.Decision, "Attack", dir);
                return (true, $"Attack {dir}");
            }
            case "open_door":
            {
                var dir = ParseDirection(json);
                Refl.Call(ch.Decision, "OpenDoor", dir);
                return (true, $"OpenDoor {dir}");
            }
            case "close_door":
            {
                var dir = ParseDirection(json);
                Refl.Call(ch.Decision, "CloseDoor", dir);
                return (true, $"CloseDoor {dir}");
            }
            case "kick_door":
            {
                var dir = ParseDirection(json);
                Refl.Call(ch.Decision, "KickDoor", dir);
                return (true, $"KickDoor {dir}");
            }
            case "walk_to":
            {
                int tx = json["x"]!.GetValue<int>();
                int ty = json["y"]!.GetValue<int>();
                var map = ch.Square?.Map;
                if (map == null || !map.IsValid(tx, ty)) return (false, "Invalid target coordinates");
                var targetSq = map[tx, ty];
                Refl.Call(actor.Target, "Interact", targetSq, true);
                return (true, $"Target.Interact ({tx}, {ty})");
            }
            case "pickup":
            {
                var reachAssets = (Refl.Call(ch, "GetReachAssets") as IEnumerable)?.Cast<Asset>().ToList() ?? new List<Asset>();
                if (reachAssets.Count == 0) return (false, "No assets on floor");
                int idx = json["index"]?.GetValue<int>() ?? 0;
                if (idx < 0 || idx >= reachAssets.Count) return (false, "Invalid floor asset index");
                Refl.Call(ch.Decision, "TakeAsset", reachAssets[idx], 0);
                return (true, $"TakeAsset [{idx}]");
            }
            case "select_square":
            case "operate_square":
            case "action_square":
            {
                var map = ch.Square?.Map;
                if (map == null) return (false, "No active map");
                Square targetSq = null;
                if (json["x"] != null && json["y"] != null)
                {
                    int tx = json["x"]!.GetValue<int>();
                    int ty = json["y"]!.GetValue<int>();
                    if (!map.IsValid(tx, ty)) return (false, "Invalid coordinates");
                    targetSq = map[tx, ty];
                }
                else
                {
                    var dir = ParseDirection(json);
                    targetSq = dir == Direction.Self ? ch.Square : ch.Square?.Adjacent(dir);
                }
                if (targetSq == null) return (false, "Target square is null");

                if (type == "operate_square")
                {
                    Refl.Call(stage, "OperateSquare", targetSq);
                    return (true, $"OperateSquare ({targetSq.X}, {targetSq.Y})");
                }
                var gestureType = typeof(Shell).Assembly.GetType("Pathos.Gesture");
                var mod = Activator.CreateInstance(typeof(Inv.KeyModifier), nonPublic: true);
                var gesture = Activator.CreateInstance(gestureType!, System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.Public | System.Reflection.BindingFlags.NonPublic, null, new object[] { targetSq, mod }, null);
                if (type == "action_square")
                {
                    Refl.Call(stage, "ActionSquare", gesture);
                    return (true, $"ActionSquare ({targetSq.X}, {targetSq.Y})");
                }
                bool kb = json["keyboard"]?.GetValue<bool>() ?? false;
                Refl.Call(stage, "SelectSquare", gesture, kb);
                return (true, $"SelectSquare ({targetSq.X}, {targetSq.Y})");
            }
            case "push_boulder":
            {
                var dir = ParseDirection(json);
                Refl.Call(ch.Decision, "PushBoulder", dir);
                return (true, $"PushBoulder {dir}");
            }
            case "operate_asset":
            case "action_asset":
            {
                bool onFloor = json["on_floor"]?.GetValue<bool>() ?? false;
                var list = onFloor
                    ? ((Refl.Call(ch, "GetReachAssets") as IEnumerable)?.Cast<Asset>().ToList() ?? new List<Asset>())
                    : ch.Inventory.GetCarriedAssets().ToList();
                int idx = json["index"]?.GetValue<int>() ?? 0;
                if (idx < 0 || idx >= list.Count) return (false, "Invalid asset index");
                if (type == "action_asset")
                {
                    Refl.Call(stage, "ActionAsset", list[idx], (Motion)null);
                    return (true, $"ActionAsset {(onFloor ? "floor" : "inv")}[{idx}]");
                }
                Refl.Call(stage, "OperateAsset", ch, list[idx]);
                return (true, $"OperateAsset {(onFloor ? "floor" : "inv")}[{idx}]");
            }
            case "use":
            {
                bool onFloor = json["on_floor"]?.GetValue<bool>() ?? false;
                var list = onFloor
                    ? ((Refl.Call(ch, "GetReachAssets") as IEnumerable)?.Cast<Asset>().ToList() ?? new List<Asset>())
                    : ch.Inventory.GetCarriedAssets().ToList();
                int idx = json["index"]?.GetValue<int>() ?? 0;
                if (idx < 0 || idx >= list.Count) return (false, "Invalid asset index");
                var asset = list[idx];
                string motionName = json["motion"]?.GetValue<string>();
                var uses = asset.Item?.Uses;
                if (uses == null || uses.Count == 0) return (false, "Item has no uses");
                var use = string.IsNullOrWhiteSpace(motionName)
                    ? uses[0]
                    : uses.FirstOrDefault(u =>
                        string.Equals(u.Motion?.PresentName, motionName, StringComparison.OrdinalIgnoreCase) ||
                        string.Equals(u.Motion?.PastName, motionName, StringComparison.OrdinalIgnoreCase));
                if (use == null) return (false, $"Motion '{motionName}' not valid for item");
                Direction? dir = json["dir"] != null ? ParseDirection(json) : null;
                Square floorSq = onFloor ? ch.Square : null;
                Refl.Call(ch.Decision, "UseAsset", floorSq, asset, use.Motion, (Asset)null, dir, (string)null);
                return (true, $"UseAsset {(onFloor ? "floor" : "inv")} {use.Motion.PresentName}");
            }
            case "equip":
            {
                var carried = ch.Inventory.GetCarriedAssets().ToList();
                int idx = json["index"]?.GetValue<int>() ?? 0;
                if (idx < 0 || idx >= carried.Count) return (false, "Invalid inventory index");
                var asset = carried[idx];
                var gen = Refl.Get(engine, "Generator");
                var slot = (Slot)Refl.Call(gen, "GetSlot", ch, asset.Item);
                if (slot == null) return (false, "Item has no equip slot");
                Refl.Call(ch.Decision, "EquipAsset", slot, asset, (Asset)null);
                return (true, $"EquipAsset {slot.Name}");
            }
            case "drop":
            {
                var carried = ch.Inventory.GetCarriedAssets().ToList();
                int idx = json["index"]?.GetValue<int>() ?? 0;
                if (idx < 0 || idx >= carried.Count) return (false, "Invalid inventory index");
                Refl.Call(ch.Decision, "DropAsset", carried[idx], 0);
                return (true, $"DropAsset [{idx}]");
            }
            case "cast":
            {
                string spellName = json["spell"]?.GetValue<string>() ?? "";
                var spells = ch.Knowledge.GetLearnedSpells().ToList();
                var spell = spells.FirstOrDefault(s => string.Equals(s.Name, spellName, StringComparison.OrdinalIgnoreCase))
                    ?? spells.FirstOrDefault(s => s.Name.Contains(spellName, StringComparison.OrdinalIgnoreCase));
                if (spell == null) return (false, $"Spell '{spellName}' not found");
                var dir = ParseDirection(json);
                Refl.Call(ch.Decision, "CastSpell", spell, (Asset)null, dir);
                return (true, $"CastSpell {spell.Name} {dir}");
            }
            case "traverse":
            {
                var passage = ch.Square?.Passage;
                if (passage == null) return (false, "Not standing on a passage/stairs");
                Refl.Call(ch.Decision, "TraversePassage", passage.Portal.Traversal);
                return (true, $"TraversePassage {passage.Portal.Traversal}");
            }
            case "rest":
            {
                int turns = json["turns"]?.GetValue<int>() ?? 10;
                Refl.Call(actor.Target, "Rest", turns);
                return (true, $"Rest {turns} turns");
            }
            case "search":
            {
                int turns = json["turns"]?.GetValue<int>() ?? 1;
                if (turns <= 1)
                    Refl.Call(ch.Decision, "Search");
                else
                    Refl.Call(actor.Target, "Search", turns);
                return (true, $"Search {turns} turns");
            }
            case "wait":
            {
                Refl.Call(ch.Decision, "Wait");
                return (true, "Wait 1 turn");
            }
            case "pray":
            {
                Refl.Call(ch.Decision, "Pray");
                return (true, "Pray");
            }
            default:
                return (false, $"Unsupported action type '{type}'");
        }
    }

    private static List<string> CollectEntityHazards(Character target)
    {
        var list = new List<string>();
        void AddUnique(string tag)
        {
            if (!string.IsNullOrWhiteSpace(tag) && !list.Contains(tag))
                list.Add(tag);
        }
        void ScanApply(object apply, string prefix)
        {
            if (apply == null) return;
            if (Refl.Get(apply, "Effects") is not IEnumerable effects) return;
            foreach (var eff in effects)
            {
                if (eff == null) continue;
                string ename = eff.GetType().Name;
                if (ename == "DegradeItemEffect")
                {
                    AddUnique($"{prefix}:degrade_gear");
                }
                else if (ename == "ApplyTransientEffect" || ename == "AreaTransientEffect")
                {
                    var prop = Refl.Get(eff, "Property");
                    string pname = Refl.Get(prop, "Name") as string;
                    if (!string.IsNullOrWhiteSpace(pname)) AddUnique($"{prefix}:{pname}");
                }
                else if (ename == "AfflictEntityEffect")
                {
                    if (Refl.Get(eff, "AfflictionArray") is IEnumerable arr)
                    {
                        foreach (var af in arr)
                        {
                            string aname = Refl.Get(af, "Name") as string;
                            if (!string.IsNullOrWhiteSpace(aname)) AddUnique($"{prefix}:afflict:{aname}");
                        }
                    }
                }
                else if (ename == "StealItemEffect")
                {
                    AddUnique($"{prefix}:steal");
                }
                else if (ename == "HarmEntityEffect")
                {
                    var elem = Refl.Get(eff, "Element");
                    string elName = Refl.Get(elem, "Name") as string;
                    if (!string.IsNullOrWhiteSpace(elName)) AddUnique($"{prefix}:{elName}");
                }
                else if (ename == "WhenChanceEffect")
                {
                    ScanApply(Refl.Get(eff, "ThenApply"), prefix);
                }
            }
        }
        try
        {
            if (Refl.Call(target, "GetMeleeAttacks") is IEnumerable meleeAttacks)
            {
                foreach (var atk in meleeAttacks)
                {
                    var dmgElem = Refl.Get(atk, "DamageElement");
                    string dmgName = Refl.Get(dmgElem, "Name") as string;
                    if (!string.IsNullOrWhiteSpace(dmgName) && !string.Equals(dmgName, "Physical", StringComparison.OrdinalIgnoreCase))
                        AddUnique($"melee:{dmgName}");
                    ScanApply(Refl.Get(atk, "Apply"), "melee");
                    var cast = Refl.Get(atk, "Cast");
                    if (cast != null && Refl.Get(cast, "Explosion") != null)
                        AddUnique("melee:explosion");
                }
            }
            if (Refl.Call(target, "GetImpactRetaliations") is IEnumerable rets)
            {
                foreach (var ret in rets)
                {
                    ScanApply(Refl.Get(ret, "Apply"), "retaliate");
                    var cast = Refl.Get(ret, "Cast");
                    if (cast != null && Refl.Get(cast, "Explosion") != null)
                        AddUnique("retaliate:explosion");
                }
            }
        }
        catch { }
        return list;
    }

    private static void RouteKey(object stage, Inv.Key key)
    {
        var mod = Activator.CreateInstance(typeof(Inv.KeyModifier), nonPublic: true);
        var ks = Activator.CreateInstance(typeof(Inv.Keystroke), System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.Public | System.Reflection.BindingFlags.NonPublic, null, new object[] { key, mod }, null);
        Refl.Call(stage, "RouteKeystroke", ks);
    }

    private static Direction ParseDirection(JsonObject json)
    {
        var dirStr = json["dir"]?.GetValue<string>();
        if (!string.IsNullOrWhiteSpace(dirStr))
        {
            if (Enum.TryParse<Direction>(dirStr, ignoreCase: true, out var d))
                return d;
            switch (dirStr.ToLowerInvariant())
            {
                case "n": case "up": return Direction.North;
                case "s": case "down": return Direction.South;
                case "e": case "right": return Direction.East;
                case "w": case "left": return Direction.West;
                case "ne": return Direction.NorthEast;
                case "nw": return Direction.NorthWest;
                case "se": return Direction.SouthEast;
                case "sw": return Direction.SouthWest;
                case "self": case ".": return Direction.Self;
            }
        }
        if (json["dx"] != null || json["dy"] != null)
        {
            int dx = Math.Sign(json["dx"]?.GetValue<int>() ?? 0);
            int dy = Math.Sign(json["dy"]?.GetValue<int>() ?? 0);
            return (dx, dy) switch
            {
                (0, -1) => Direction.North,
                (0, 1) => Direction.South,
                (1, 0) => Direction.East,
                (-1, 0) => Direction.West,
                (1, -1) => Direction.NorthEast,
                (-1, -1) => Direction.NorthWest,
                (1, 1) => Direction.SouthEast,
                (-1, 1) => Direction.SouthWest,
                _ => Direction.Self
            };
        }
        return Direction.Self;
    }
}
