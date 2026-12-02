using System;
using System.IO;
using System.Windows.Threading;
using Pathos;

namespace PathosAgentBridge;

public sealed class AgentBridgeExpansion : Expansion
{
    private static BridgeServer _server;

    public AgentBridgeExpansion(OfficialCampaign campaign)
        : base(campaign, "agent_bridge", "Agent HTTP Bridge")
    {
        try
        {
            var invApp = Inv.Application.Access();
            var dispatcher = System.Windows.Application.Current?.Dispatcher ?? Dispatcher.CurrentDispatcher;

            var shell = Refl.FindInstanceInObjectGraph(
                invApp,
                obj => obj.GetType().FullName == "Pathos.Shell",
                maxDepth: 5);

            if (shell == null)
            {
                LogBridge("ERROR: Unable to locate Pathos.Shell from Inv.Application.");
                return;
            }

            int port = 18765;
            if (int.TryParse(Environment.GetEnvironmentVariable("PATHOS_BRIDGE_PORT"), out int envPort) && envPort > 0)
                port = envPort;

            _server ??= new BridgeServer(shell, invApp, dispatcher, port);
            _server.Start();

            invApp.StopEvent += () =>
            {
                try { _server?.Stop(); } catch { }
            };

            LogBridge($"Started AgentBridge HTTP server on http://127.0.0.1:{port}/");
        }
        catch (Exception ex)
        {
            LogBridge("Exception in AgentBridgeExpansion ctor: " + ex);
        }
    }

    internal static void LogBridge(string msg)
    {
        try
        {
            var logPath = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "Logs", "AgentBridge.log");
            Directory.CreateDirectory(Path.GetDirectoryName(logPath)!);
            File.AppendAllText(logPath, $"[{DateTime.Now:HH:mm:ss.fff}] {msg}{Environment.NewLine}");
        }
        catch { }
    }
}
