// Tiny stdio launcher shared by Codex and Claude Code, also usable without a shell.
using System;
using System.IO;
using System.Reflection;
using System.Diagnostics;
using System.Text.RegularExpressions;
using System.Linq;
[assembly: AssemblyTitle("Personal Workbench plugin")]
[assembly: AssemblyVersion("1.14.0.0")]
internal static class Link {
    static int Main(string[] args) {
        try {
            string dir=AppDomain.CurrentDomain.BaseDirectory;
            string root=File.ReadAllText(Path.Combine(dir,"core.path")).Trim();
            if (root.Length<4 || !Path.IsPathRooted(root) || root[1]!=':' || root[2]!='\\' ||
                !String.Equals(root,Path.GetFullPath(root),StringComparison.OrdinalIgnoreCase))
                throw new FileNotFoundException();
            string python=Path.Combine(root,"runtime","python.exe");
            bool show=args.Length==1 && args[0]=="window";
            if(!show && (args.Length==0 || !new[]{"serve","list","check","open","login","--help","-h"}.Contains(args[0])
                || args.Any(a=>!Regex.IsMatch(a,@"\A[a-zA-Z0-9._:=\-]{1,320}\z")))) return 2;
            string script=Path.Combine(root,"skills","personal-workbench",show?"launch.py":"network_api.py");
            if(!File.Exists(python)||!File.Exists(script))throw new FileNotFoundException();
            var info=new ProcessStartInfo(python,"-I -B -X utf8 \""+script+"\""+(show?"":" "+String.Join(" ",args)));
            info.UseShellExecute=false;
            info.WorkingDirectory=Path.GetDirectoryName(script);
            using(Process p=Process.Start(info)){
                p.WaitForExit();
                return p.ExitCode;
            }
        } catch(Exception) {
            Console.Error.WriteLine("Personal Workbench 1.14 could not find the shared workbench. Run the installer to reconnect this plugin.");
            return 1;
        }
    }
}
