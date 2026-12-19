// NymphHandler - forwards nymphnerds:// "Mod Manager Download" links to the
// Nymph Nerds plugin running inside Mod Organizer 2 (named pipe "NymphNerdsMO2").
// If MO2 is not running it starts it and waits for the plugin to come up.
//
// Registered by the plugin as:  "NymphHandler.exe" "<path>\ModOrganizer.exe" "%1"

using System;
using System.Diagnostics;
using System.IO;
using System.IO.Pipes;
using System.Linq;
using System.Text;
using System.Threading;
using System.Windows.Forms;

namespace NymphHandler
{
    internal static class Program
    {
        private const string PipeName = "NymphNerdsMO2";
        private const string Scheme = "nymphnerds://";
        private const int StartupWaitSeconds = 120;

        [STAThread]
        private static int Main(string[] args)
        {
            string link = args.FirstOrDefault(a => a.StartsWith(Scheme, StringComparison.OrdinalIgnoreCase));
            string mo2Exe = args.FirstOrDefault(a => a.EndsWith(".exe", StringComparison.OrdinalIgnoreCase))
                            ?? DefaultMo2Path();

            if (link == null)
            {
                Info("This is the Nymph Nerds link handler for Mod Organizer 2.\n\n" +
                     "Click \"Mod Manager Download\" on nymphnerds.com to send a mod to MO2.\n" +
                     "To set it up, open MO2 > Tools > Nymph Nerds > " +
                     "Associate with \"Mod Manager Download\" links.");
                return 0;
            }
            if (link.Length > 4000)
            {
                Error("That link is too long to be a Nymph Nerds download link.");
                return 2;
            }

            string reply;
            if (TrySend(link, 1500, out reply))
                return Finish(reply);

            bool running = Process.GetProcessesByName("ModOrganizer").Length > 0;
            if (!running)
            {
                if (mo2Exe == null || !File.Exists(mo2Exe))
                {
                    Error("Mod Organizer 2 is not running and ModOrganizer.exe could not be found.\n" +
                          "Start MO2, then click the download button again.");
                    return 3;
                }
                try
                {
                    Process.Start(new ProcessStartInfo(mo2Exe)
                    {
                        WorkingDirectory = Path.GetDirectoryName(mo2Exe),
                        UseShellExecute = true
                    });
                }
                catch (Exception ex)
                {
                    Error("Could not start Mod Organizer 2:\n" + ex.Message);
                    return 3;
                }
            }

            DateTime deadline = DateTime.UtcNow.AddSeconds(running ? 5 : StartupWaitSeconds);
            while (DateTime.UtcNow < deadline)
            {
                Thread.Sleep(1000);
                if (TrySend(link, 1000, out reply))
                    return Finish(reply);
            }

            Error(running
                ? "Mod Organizer 2 is running but the Nymph Nerds plugin did not answer.\n" +
                  "Check that the plugin is installed and enabled (Settings > Plugins)."
                : "Mod Organizer 2 did not finish starting in time.\n" +
                  "Once it is open, click the download button again.");
            return 4;
        }

        private static int Finish(string reply)
        {
            // The plugin shows its own warning inside MO2 when something is wrong.
            return reply != null && reply.StartsWith("OK") ? 0 : 1;
        }

        private static bool TrySend(string link, int timeoutMs, out string reply)
        {
            reply = null;
            try
            {
                using (var pipe = new NamedPipeClientStream(".", PipeName, PipeDirection.InOut))
                {
                    pipe.Connect(timeoutMs);
                    byte[] data = Encoding.UTF8.GetBytes(link + "\n");
                    pipe.Write(data, 0, data.Length);
                    pipe.Flush();

                    var buffer = new byte[1024];
                    var sb = new StringBuilder();
                    var readDeadline = DateTime.UtcNow.AddSeconds(10);
                    while (DateTime.UtcNow < readDeadline)
                    {
                        int n = pipe.Read(buffer, 0, buffer.Length);
                        if (n <= 0) break;
                        sb.Append(Encoding.UTF8.GetString(buffer, 0, n));
                        if (sb.ToString().Contains("\n")) break;
                    }
                    reply = sb.ToString().Trim();
                    return true;
                }
            }
            catch (TimeoutException) { return false; }
            catch (IOException) { return false; }
            catch (UnauthorizedAccessException) { return false; }
        }

        private static string DefaultMo2Path()
        {
            // Handler lives in <MO2>\plugins\nymphnerds\
            string here = AppDomain.CurrentDomain.BaseDirectory;
            string candidate = Path.GetFullPath(Path.Combine(here, "..", "..", "ModOrganizer.exe"));
            return File.Exists(candidate) ? candidate : null;
        }

        private static void Info(string text) =>
            MessageBox.Show(text, "Nymph Nerds", MessageBoxButtons.OK, MessageBoxIcon.Information);

        private static void Error(string text) =>
            MessageBox.Show(text, "Nymph Nerds", MessageBoxButtons.OK, MessageBoxIcon.Warning);
    }
}
