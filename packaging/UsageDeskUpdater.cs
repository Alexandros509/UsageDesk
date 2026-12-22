// Windows .NET Framework 4.8. Run from a private working directory outside the bundle.
using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;

static class UsageDeskUpdater {
    const string PublicKey = "RUNTMSAAAADotYqCLrdYixh3Mrt8Pj8MYu2iWAHwILUz3lY6O1h+6J5LFmUp6uas64CfyFNhJfajB/gYgV4laAYKpYzQjsp8";
    const string Exe = "UsageDesk.exe";
    static readonly string Work = AppDomain.CurrentDomain.BaseDirectory;
    static string FileAt(string name) { return Path.Combine(Work, name); }
    static void Require(bool ok) { if (!ok) throw new InvalidDataException(); }

    static byte[] SignedFile(string name) {
        byte[] manifest = File.ReadAllBytes(FileAt(name));
        byte[] sig = Convert.FromBase64String(File.ReadAllText(FileAt(name + ".sig")));
        using (var key = CngKey.Import(Convert.FromBase64String(PublicKey), CngKeyBlobFormat.EccPublicBlob))
        using (var ec = new ECDsaCng(key)) {
            ec.HashAlgorithm = CngAlgorithm.Sha256;
            Require(ec.VerifyData(manifest, sig));
        }
        return manifest;
    }

    // Authenticating the exact canonical bytes binds the product, version and ZIP digest.
    static string Manifest(string version) {
        Require(Regex.IsMatch(version, @"\A[0-9]+\.[0-9]+\.[0-9]+(-(alpha|beta|rc)\.[0-9]+)?\z"));
        string text = Encoding.UTF8.GetString(SignedFile("update.json"));
        Require(text.StartsWith("{\"product\":\"UsageDesk-windows-x64\",\"version\":\"" + version + "\",", StringComparison.Ordinal));
        return text;
    }

    static FileStream Verified(string version) {
        string manifest = Manifest(version);
        var file = File.OpenRead(FileAt("package.zip"));
        try {
            string hash;
            using (var sha = SHA256.Create())
                hash = BitConverter.ToString(sha.ComputeHash(file)).Replace("-", "").ToLowerInvariant();
            string expected = "{\"product\":\"UsageDesk-windows-x64\",\"version\":\"" + version +
                "\",\"size\":" + file.Length + ",\"sha256\":\"" + hash + "\"}";
            Require(manifest == expected);
            file.Position = 0;
            return file;
        } catch { file.Dispose(); throw; }
    }

    static void Extract(FileStream file, string stage) {
        long remaining = 512L * 1024 * 1024;
        using (var zip = new ZipArchive(file, ZipArchiveMode.Read)) {
            Require(zip.Entries.Count <= 8000);
            foreach (var item in zip.Entries) {
                string name = item.FullName;
                Require(name.StartsWith("UsageDesk/", StringComparison.Ordinal));
                string relative = name.Substring("UsageDesk/".Length);
                foreach (var part in relative.Split('/'))
                    Require(part.Length > 0 && part.TrimEnd(' ', '.') == part &&
                            part.IndexOfAny(Path.GetInvalidFileNameChars()) < 0);
                string path = Path.GetFullPath(Path.Combine(stage, relative));
                Require(path.StartsWith(stage + "\\", StringComparison.OrdinalIgnoreCase));
                remaining -= item.Length;
                Require(remaining >= 0);
                Directory.CreateDirectory(Path.GetDirectoryName(path));
                using (var input = item.Open())
                using (var output = new FileStream(path, FileMode.CreateNew, FileAccess.Write))
                    input.CopyTo(output);
            }
        }
        Require(File.Exists(Path.Combine(stage, Exe)) && File.Exists(Path.Combine(stage, "UsageDeskUpdater.exe"))
                && Directory.Exists(Path.Combine(stage, "_internal")));
    }

    static Process Start(string root, string data, string ready, string version) {
        var start = new ProcessStartInfo(Path.Combine(root, Exe), "--window --data-dir \"" + data + "\"");
        start.UseShellExecute = false;
        start.WorkingDirectory = root;
        start.EnvironmentVariables["PYINSTALLER_RESET_ENVIRONMENT"] = "1";
        start.EnvironmentVariables["USAGEDESK_READY_EVENT"] = ready;
        start.EnvironmentVariables["USAGEDESK_TARGET_VERSION"] = version;
        return Process.Start(start);
    }

    static void Move(string src, string dst) {
        for (int i = 0; ; ++i) {
            try { Directory.Move(src, dst); return; }
            catch (IOException) { if (i >= 24) throw; Thread.Sleep(200); }
        }
    }

    static void BackupSettings(string data) {
        string backup = Path.Combine(data, "updates", "previous-settings");
        Directory.CreateDirectory(backup);
        foreach (var file in Directory.GetFiles(data)) {
            string ext = Path.GetExtension(file).ToLowerInvariant();
            if (ext == ".json" || ext == ".ini")
                File.Copy(file, Path.Combine(backup, Path.GetFileName(file)), true);
        }
    }

    static void Apply(string version, int pid, string directory) {
        var parent = Process.GetProcessById(pid);
        string executable = parent.MainModule.FileName;
        Require(Path.GetFileName(executable) == Exe);
        string root = Path.GetDirectoryName(executable);
        string data = Path.GetFullPath(directory);
        Require(!data.StartsWith(root + "\\", StringComparison.OrdinalIgnoreCase) &&
                !data.Equals(root, StringComparison.OrdinalIgnoreCase));
        Require(File.Exists(Path.Combine(root, "UsageDeskUpdater.exe")) &&
                Directory.Exists(Path.Combine(root, "_internal")) &&
                (File.GetAttributes(root) & FileAttributes.ReparsePoint) == 0);
        string stage = root + ".stage-" + Guid.NewGuid().ToString("N");
        string previous = root + ".previous";
        string marker = ".usagedesk-previous";
        if (Directory.Exists(previous))
            Require(File.Exists(Path.Combine(previous, marker)) &&
                    File.ReadAllText(Path.Combine(previous, marker)) == root &&
                    (File.GetAttributes(previous) & FileAttributes.ReparsePoint) == 0);
        bool stopped = false, moved = false, installed = false;
        try {
            using (var file = Verified(version)) Extract(file, stage);
            Require(!parent.HasExited);
            File.WriteAllText(FileAt("prepared"), version);
            Require(parent.WaitForExit(90000));
            stopped = true;
            Require(File.Exists(FileAt("approved")));
            BackupSettings(data);
            if (Directory.Exists(previous)) {
                // Retire only the backup created by an earlier successful handoff.
                Require(File.Exists(Path.Combine(previous, Exe)) &&
                    Directory.Exists(Path.Combine(previous, "_internal")));
                Directory.Delete(previous, true);
            }
            Move(root, previous);
            moved = true;
            Move(stage, root);
            installed = true;
            File.WriteAllText(Path.Combine(previous, marker), root);
            string build = Path.Combine(previous, ".usagedesk-build");
            if (File.Exists(build)) File.WriteAllText(Path.Combine(root, ".usagedesk-build"), version);
            string id = @"Local\UsageDesk-" + Guid.NewGuid().ToString("N");
            using (var signal = new EventWaitHandle(false, EventResetMode.ManualReset, id))
            using (var child = Start(root, data, id, version)) {
                for (int i = 0; i < 180 && !child.HasExited; i++)
                    if (signal.WaitOne(250) && !child.WaitForExit(1500)) {
                        try {
                            File.Delete(Path.Combine(data, "updates", "failed"));
                            File.Delete(FileAt("package.zip"));
                        }
                        catch (IOException) { }
                        catch (UnauthorizedAccessException) { }
                        return;
                    }
                if (!child.HasExited) { child.Kill(); child.WaitForExit(10000); }
                throw new InvalidOperationException("Startup failed");
            }
        } catch {
            if (stopped && File.Exists(FileAt("approved"))) {
                if (installed) Move(root, stage);
                if (moved) Move(previous, root);
                try { File.WriteAllText(Path.Combine(data, "updates", "failed"), version); }
                finally { Start(root, data, "", ""); }
            }
            throw;
        } finally {
            if (Directory.Exists(stage)) Directory.Delete(stage, true);
        }
    }

    [STAThread]
    static int Main(string[] args) {
        try {
            if (args.Length == 1 && args[0] == "channels") {
                SignedFile("channels.payload");
                return 0;
            }
            if (args.Length == 2 && args[0] == "manifest") {
                Manifest(args[1]);
                return 0;
            }
            if (args.Length == 2 && args[0] == "verify") {
                using (Verified(args[1])) return 0;
            }
            Require(args.Length == 4 && args[0] == "apply");
            Apply(args[1], int.Parse(args[2]), args[3]);
            return 0;
        } catch (Exception ex) {
            try { File.WriteAllText(FileAt("error.txt"), ex.GetType().Name + " " + ex.HResult); }
            catch (IOException) { }
            return 1;
        }
    }
}
