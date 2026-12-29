using System;
using System.IO;
using System.Diagnostics;
using System.Reflection;
using System.Windows.Forms;
[assembly: AssemblyTitle("Personal Workbench")]
[assembly: AssemblyDescription("Personal Workbench 个人工作台")]
[assembly: AssemblyFileVersion("1.14.0.0")]
[assembly: AssemblyVersion("1.14.0.0")]

internal static class Launcher
{
    [STAThread] static int Main()
    {
        try
        {
            string root = Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"core");
            string python = Path.Combine(root, "runtime", "pythonw.exe");
            string src = Path.Combine(root, "skills", "personal-workbench");
            string main = Path.Combine(src,"launch.py");
            if (!File.Exists(python) || !File.Exists(main)) throw new FileNotFoundException();
            ProcessStartInfo info = new ProcessStartInfo(python, "-I -B -X utf8 \"" + main + "\"");
            info.UseShellExecute = false;
            info.WorkingDirectory = src;
            info.CreateNoWindow = true;
            using (Process app = Process.Start(info))
            {
                if (app.WaitForExit(30000) && app.ExitCode==0) return 0;
            }
        }
        catch(Exception) {}
        MessageBox.Show("工作台未能打开。请确认完整的安装文件夹仍在原位，退出旧版后重试。若问题持续，请用完整安装包装到新目录。", "Personal Workbench", MessageBoxButtons.OK, MessageBoxIcon.Warning);
        return 1;
    }
}
