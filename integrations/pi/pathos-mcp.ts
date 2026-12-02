/**
 * pathos-mcp — Pathos Desktop Expansion MCP Bridge for Pi
 *
 * 通用 Pi 扩展模板：将仓库根目录下的 `mcp_server.py` 以懒加载长连接 stdio MCP 子进程方式接入 Pi，
 * 注册 `pathos_mcp` 工具供 Agent 自主观察局面、思考规划并实时操控游戏。
 *
 * 部署方式：
 *   1. 将本文件复制到 `~/.pi/agent/extensions/pathos-mcp.ts`（或直接指向本文件）。
 *   2. 若复制到 Pi 扩展目录，请设置环境变量 `PATHOS_MCP_DIR=/path/to/pathos-mcp`；
 *      若直接从本仓库 `integrations/pi/` 加载，默认自动解析到上级仓库根目录。
 *   3. 可选设置 `PATHOS_PYTHON` 指定 Python 解释器路径（默认 `"python"`）。
 *
 * 命令：
 *   /pathos status   查看当前 Pathos MCP 子进程状态
 *   /pathos restart  重启 Pathos MCP 子进程
 *   /pathos stop     停止 Pathos MCP 子进程
 */

import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";
import { StringEnum } from "@earendil-works/pi-ai";
import { Type } from "typebox";
import { spawn, type ChildProcessWithoutNullStreams } from "node:child_process";
import * as fs from "node:fs";
import * as path from "node:path";
import * as readline from "node:readline";
import { fileURLToPath } from "node:url";

const CURRENT_DIR =
	typeof __dirname !== "undefined" ? __dirname : path.dirname(fileURLToPath(import.meta.url));
const MCP_ROOT = process.env.PATHOS_MCP_DIR || path.resolve(CURRENT_DIR, "..", "..");
const MCP_PACKAGE_DIR = path.join(MCP_ROOT, "pathos_mcp");
const MCP_SERVER_SCRIPT = path.join(MCP_ROOT, "mcp_server.py");
const PYTHON_BIN = process.env.PATHOS_PYTHON || "python";
const MAX_OUTPUT_CHARS = 32000;

function scanDirMaxMtimeMs(dir: string): number {
	let maxMt = 0;
	try {
		for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
			const fullPath = path.join(dir, entry.name);
			if (entry.isDirectory()) {
				const subMt = scanDirMaxMtimeMs(fullPath);
				if (subMt > maxMt) maxMt = subMt;
			} else if (entry.name.endsWith(".py") || entry.name.endsWith(".json")) {
				const st = fs.statSync(fullPath);
				if (st.mtimeMs > maxMt) maxMt = st.mtimeMs;
			}
		}
	} catch {
		return 0;
	}
	return maxMt;
}

function getMcpMaxMtimeMs(): number {
	let maxMt = scanDirMaxMtimeMs(MCP_PACKAGE_DIR);
	try {
		const entryMt = fs.statSync(MCP_SERVER_SCRIPT).mtimeMs;
		if (entryMt > maxMt) maxMt = entryMt;
	} catch {
		// ignore
	}
	return maxMt;
}

const PATHOS_TOOLS = [
	"pathos_health",
	"pathos_get_state",
	"pathos_get_ui",
	"pathos_get_tips",
	"pathos_combat_and_proficiency",
	"pathos_item_guide",
	"pathos_act",
	"pathos_act_batch",
	"pathos_navigate",
	"pathos_think",
	"pathos_postgame_audit",
] as const;

type PathosToolName = (typeof PATHOS_TOOLS)[number];

interface PendingRpc {
	resolve: (val: unknown) => void;
	reject: (err: Error) => void;
	timer: ReturnType<typeof setTimeout>;
}

class PathosMcpStdioClient {
	private proc: ChildProcessWithoutNullStreams | null = null;
	private rl: readline.Interface | null = null;
	private nextId = 1;
	private pending = new Map<number, PendingRpc>();
	private initPromise: Promise<void> | null = null;
	private stderrTail: string[] = [];
	private startedMtimeMs = 0;

	public isRunning(): boolean {
		return this.proc !== null && this.proc.exitCode === null && !this.proc.killed;
	}

	public async ensureStarted(): Promise<void> {
		const latestMt = getMcpMaxMtimeMs();
		if (this.isRunning() && this.initPromise && latestMt <= this.startedMtimeMs) {
			return this.initPromise;
		}
		this.stop();
		this.startedMtimeMs = latestMt;

		const child = spawn(PYTHON_BIN, ["-u", MCP_SERVER_SCRIPT], {
			cwd: MCP_ROOT,
			env: {
				...process.env,
				PYTHONIOENCODING: "utf-8",
				PYTHONUTF8: "1",
			},
			stdio: ["pipe", "pipe", "pipe"],
			windowsHide: true,
		});

		this.proc = child;
		this.stderrTail = [];

		child.stderr.setEncoding("utf8");
		child.stderr.on("data", (chunk: string) => {
			for (const line of chunk.split(/\r?\n/)) {
				if (line.trim()) {
					this.stderrTail.push(line.trim());
					if (this.stderrTail.length > 20) this.stderrTail.shift();
				}
			}
		});

		const rl = readline.createInterface({ input: child.stdout, crlfDelay: Infinity });
		this.rl = rl;

		rl.on("line", (line: string) => {
			const trimmed = line.trim();
			if (!trimmed || !trimmed.startsWith("{")) return;
			try {
				const msg = JSON.parse(trimmed) as {
					id?: number;
					result?: unknown;
					error?: { code?: number; message?: string };
				};
				if (typeof msg.id === "number") {
					const entry = this.pending.get(msg.id);
					if (entry) {
						clearTimeout(entry.timer);
						this.pending.delete(msg.id);
						if (msg.error) {
							entry.reject(new Error(msg.error.message || JSON.stringify(msg.error)));
						} else {
							entry.resolve(msg.result);
						}
					}
				}
			} catch {
				// ignore non-JSON lines
			}
		});

		const rejectAll = (reason: string) => {
			for (const [, entry] of this.pending) {
				clearTimeout(entry.timer);
				entry.reject(new Error(reason));
			}
			this.pending.clear();
		};

		child.on("error", (err) => {
			rejectAll(`pathos-mcp process error: ${err.message}`);
			this.proc = null;
			this.initPromise = null;
		});

		child.on("exit", (code, signal) => {
			const tail = this.stderrTail.length ? ` | stderr: ${this.stderrTail.join(" ; ")}` : "";
			rejectAll(`pathos-mcp exited (code=${code}, signal=${signal})${tail}`);
			this.proc = null;
			this.initPromise = null;
		});

		this.initPromise = (async () => {
			await this.sendRpc(
				"initialize",
				{
					protocolVersion: "2024-11-05",
					capabilities: {},
					clientInfo: { name: "pi-pathos-mcp", version: "1.0.0" },
				},
				15000,
			);
			this.sendNotification("notifications/initialized", {});
		})();

		return this.initPromise;
	}

	private sendNotification(method: string, params: Record<string, unknown>): void {
		if (!this.proc || !this.isRunning()) return;
		this.proc.stdin.write(JSON.stringify({ jsonrpc: "2.0", method, params }) + "\n", "utf8");
	}

	private sendRpc(
		method: string,
		params: Record<string, unknown>,
		timeoutMs: number,
		signal?: AbortSignal,
	): Promise<unknown> {
		return new Promise((resolve, reject) => {
			if (!this.proc || !this.isRunning()) {
				reject(new Error("pathos-mcp process is not running."));
				return;
			}
			if (signal?.aborted) {
				reject(new Error("Operation aborted."));
				return;
			}

			const id = this.nextId++;
			const timer = setTimeout(() => {
				this.pending.delete(id);
				reject(new Error(`pathos-mcp timeout after ${timeoutMs}ms (${method})`));
			}, timeoutMs);

			const onAbort = () => {
				clearTimeout(timer);
				this.pending.delete(id);
				reject(new Error("Operation aborted."));
			};
			signal?.addEventListener("abort", onAbort, { once: true });

			this.pending.set(id, {
				resolve: (v) => {
					signal?.removeEventListener("abort", onAbort);
					resolve(v);
				},
				reject: (e) => {
					signal?.removeEventListener("abort", onAbort);
					reject(e);
				},
				timer,
			});

			try {
				this.proc.stdin.write(JSON.stringify({ jsonrpc: "2.0", id, method, params }) + "\n", "utf8");
			} catch (err) {
				clearTimeout(timer);
				this.pending.delete(id);
				reject(err instanceof Error ? err : new Error(String(err)));
			}
		});
	}

	public async callTool(
		name: PathosToolName,
		args: Record<string, unknown>,
		signal?: AbortSignal,
	): Promise<{ content?: Array<{ type?: string; text?: string }>; isError?: boolean }> {
		await this.ensureStarted();
		const res = await this.sendRpc("tools/call", { name, arguments: args }, 35000, signal);
		return (res ?? {}) as { content?: Array<{ type?: string; text?: string }>; isError?: boolean };
	}

	public stop(): void {
		if (this.rl) {
			try {
				this.rl.close();
			} catch {}
			this.rl = null;
		}
		if (this.proc) {
			try {
				this.proc.kill();
			} catch {}
			this.proc = null;
		}
		this.initPromise = null;
	}
}

const mcp = new PathosMcpStdioClient();

export default function pathosMcpExtension(pi: ExtensionAPI) {
	pi.on("session_shutdown", () => {
		mcp.stop();
	});

	pi.registerCommand("pathos", {
		description: "管理 Pathos MCP 子进程: /pathos [status|restart|stop]",
		handler: async (args, ctx: ExtensionContext) => {
			const sub = (args ?? "").trim().toLowerCase() || "status";
			if (sub === "stop") {
				mcp.stop();
				ctx.ui.notify("Pathos MCP 已停止", "info");
				return;
			}
			if (sub === "restart") {
				mcp.stop();
				await mcp.ensureStarted();
				ctx.ui.notify("Pathos MCP 已重启就绪", "info");
				return;
			}
			ctx.ui.notify(
				`Pathos MCP 状态: ${mcp.isRunning() ? "运行中" : "未启动(首次调用自动拉起)"}`,
				"info",
			);
		},
	});

	pi.registerTool({
		name: "pathos_mcp",
		label: "Pathos MCP",
		description:
			"调用 Pathos 游戏实时游玩 MCP 工具：获取带坐标系的 ASCII 地图/实体/物品/门/楼梯/背包/可交互清单，并自动注入按场景触发的隐藏代码技巧 (contextual_tips)、身上全物品与法术从生疏到冠军(Unskilled→Champion)熟练度效果 (proficiency_brief) 以及基于游戏源码公式的实时命中率/暴击/期望伤害战力评估 (combat_assessment)；支持 pathos_combat_and_proficiency 查询完整公式与任意法术/技能6阶表，支持 pathos_item_guide 查询全部649件物品/691种怪物弱点反射银弱点/23种魔像配方/Polypile变形率与商店扫货优先级。",
		promptSnippet:
			"Pathos roguelike 游戏状态与操盘工具（若已配置 subagent/pathos-player，主会话可委派 subagent(agent=\"pathos-player\") 推进波次，避免大地图与百科输出占满主上下文）",
		promptGuidelines: [
			"游玩《Pathos》推进回合或楼层时，如有配置 `pathos-player` 子代理，可优先委派 `subagent(agent=\"pathos-player\", task=...)` 在隔离上下文操盘并返回极简战报。",
		],
		parameters: Type.Object({
			tool: StringEnum(PATHOS_TOOLS, {
				description: "要调用的 Pathos MCP 工具名",
			}),
			radius: Type.Optional(Type.Number({ description: "pathos_get_state 视野半径，默认 15" })),
			full: Type.Optional(Type.Boolean({ description: "pathos_get_state 是否返回全量已探索格子" })),
			after_log_id: Type.Optional(Type.Number({ description: "pathos_get_state 增量日志起点 ID" })),
			query: Type.Optional(
				Type.String({
					description:
						"pathos_get_tips / pathos_item_guide 关键词检索（如 '沙漠之鹰'、'巨人杀手'、'力量'、'reflection'、'龙鳞'）",
				}),
			),
			category: Type.Optional(
				Type.String({
					description:
						"pathos_get_tips 分类过滤，或 pathos_item_guide 大类过滤（shop_buy_ranking/wiki/attribute/property/element/punishment/affliction/class/skill/race/trap/shrine/diet/polymorph/material/evolution/shop/weapon/melee/reach/ranged/thrown/scroll/potion/wand/ring/book/food/boots/gloves/cloak/amulet/helmet/shield/eyewear/instrument/key/artifact/recipe/entity）",
				}),
			),
			current_scene_only: Type.Optional(
				Type.Boolean({ description: "pathos_get_tips 是否只返回匹配当前盘面的技巧（默认 true）" }),
			),
			spell_or_skill: Type.Optional(
				Type.String({
					description:
						"pathos_combat_and_proficiency 查询指定法术或技能从生疏到冠军的6阶表（留空则基于当前实时盘面全面评估）",
				}),
			),
			include_formulas: Type.Optional(
				Type.Boolean({
					description: "pathos_combat_and_proficiency 是否附带完整命中率/暴击/伤害/防御/速度/蓝耗公式（默认 true）",
				}),
			),
			action_json: Type.Optional(
				Type.String({
					description:
						"pathos_act 的动作 JSON（如 '{\"type\":\"move\",\"dir\":\"East\"}'、'{\"type\":\"open_door\",\"dir\":\"North\"}'、'{\"type\":\"use\",\"index\":0,\"on_floor\":true}'、'{\"type\":\"select_square\",\"x\":14,\"y\":23}'）",
				}),
			),
			actions_json: Type.Optional(
				Type.String({
					description:
						"pathos_act_batch 的动作数组 JSON（如 '[{\"type\":\"move\",\"dir\":\"East\"},{\"type\":\"open_door\",\"dir\":\"East\"}]'）",
				}),
			),
			target_x: Type.Optional(Type.Number({ description: "pathos_navigate 目标 X 坐标" })),
			target_y: Type.Optional(Type.Number({ description: "pathos_navigate 目标 Y 坐标" })),
			max_steps: Type.Optional(Type.Number({ description: "pathos_navigate 最大步数，默认 15" })),
			allow_traps: Type.Optional(Type.Boolean({ description: "pathos_navigate 是否允许经过已知陷阱" })),
			stop_on_hostile: Type.Optional(Type.Boolean({ description: "遇敌自动停步（默认 true）" })),
			stop_on_modal: Type.Optional(Type.Boolean({ description: "遇弹窗自动停步（默认 true）" })),
			stop_on_damage: Type.Optional(Type.Boolean({ description: "掉血自动停步（默认 true）" })),
			thought: Type.Optional(
				Type.String({
					description: "你这一步的规划/判断摘要（会同步显示在状态字幕或运行日志中）",
				}),
			),
			hero: Type.Optional(
				Type.String({
					description: "pathos_postgame_audit 英雄名（留空默认最新 .Adventure 存档）",
				}),
			),
			run_log_path: Type.Optional(
				Type.String({
					description: "pathos_postgame_audit 可选对局轨迹 JSONL 路径",
				}),
			),
			raw_json: Type.Optional(
				Type.Boolean({
					description: "pathos_postgame_audit 是否返回原始 JSON（默认 false）",
				}),
			),
		}),
		async execute(_toolCallId, params, signal) {
			const toolName = params.tool as PathosToolName;

			// 说明：本模板默认不使用 `sub-delegate` 扩展，所有工具调用直接走 `mcp.callTool()`。
			// 如你的 Pi 环境安装了 subagent/sub-delegate 扩展，并希望将重型查图/导航调用隔离到
			// `pathos-player` 子代理执行，可在此处按需接入 `isSubDelegateEnabled()` / `runSubagentTask()`。

			const args: Record<string, unknown> = {};
			if (params.radius !== undefined) args.radius = params.radius;
			if (params.full !== undefined) args.full = params.full;
			if (params.after_log_id !== undefined) args.after_log_id = params.after_log_id;
			if (params.query !== undefined) args.query = params.query;
			if (params.category !== undefined) args.category = params.category;
			if (params.current_scene_only !== undefined) args.current_scene_only = params.current_scene_only;
			if (params.spell_or_skill !== undefined) args.spell_or_skill = params.spell_or_skill;
			if (params.include_formulas !== undefined) args.include_formulas = params.include_formulas;
			if (params.action_json !== undefined) args.action_json = params.action_json;
			if (params.actions_json !== undefined) args.actions_json = params.actions_json;
			if (params.target_x !== undefined) args.target_x = params.target_x;
			if (params.target_y !== undefined) args.target_y = params.target_y;
			if (params.max_steps !== undefined) args.max_steps = params.max_steps;
			if (params.allow_traps !== undefined) args.allow_traps = params.allow_traps;
			if (params.stop_on_hostile !== undefined) args.stop_on_hostile = params.stop_on_hostile;
			if (params.stop_on_modal !== undefined) args.stop_on_modal = params.stop_on_modal;
			if (params.stop_on_damage !== undefined) args.stop_on_damage = params.stop_on_damage;
			if (params.thought !== undefined) args.thought = params.thought;
			if (params.hero !== undefined) args.hero = params.hero;
			if (params.run_log_path !== undefined) args.run_log_path = params.run_log_path;
			if (params.raw_json !== undefined) args.raw_json = params.raw_json;

			const res = await mcp.callTool(toolName, args, signal);
			let text = (res.content ?? [])
				.map((c) => c.text ?? "")
				.filter(Boolean)
				.join("\n");
			if (!text) text = JSON.stringify(res);
			if (text.length > MAX_OUTPUT_CHARS) {
				text = text.slice(0, MAX_OUTPUT_CHARS) + "\n...[truncated]";
			}

			if (res.isError) {
				throw new Error(text);
			}
			return {
				content: [{ type: "text", text }],
				details: { tool: toolName },
			};
		},
	});
}
