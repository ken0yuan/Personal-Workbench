using System;
using System.IO;
using System.Text;
using System.Linq;
using System.Diagnostics;
using System.Collections.Generic;
using System.Web.Script.Serialization;
using Microsoft.Win32;

internal sealed class Client {
    public readonly string Name, Command, Invocation;
    public readonly bool IsCodex;
    internal Client(bool codex) {
        IsCodex=codex;
        Name=codex?"Codex":"Claude Code";
        Invocation=codex?"$personal-workbench":"/personal-workbench:personal-workbench";
        Command=Locate(codex?"codex":"claude");
    }
    static string Locate(string app) {
        var folders=(Environment.GetEnvironmentVariable("PATH")??"").Split(';').ToList();
        folders.Add(Path.Combine(Environment.GetEnvironmentVariable("APPDATA")??Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),"npm"));
        folders.Add(Path.Combine(Environment.GetEnvironmentVariable("USERPROFILE")??Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),".local","bin"));
        foreach(string ext in new[]{".cmd",".exe"})
        foreach(string dir in folders){
            try{
                string path=dir.Trim().Trim('"');
                if(path.Length<3||path[1]!=':'||path[2]!='\\'||path.Contains("\""))continue;
                string abs=Path.GetFullPath(Path.Combine(path,app+ext));
                if(File.Exists(abs))return abs;
            }catch(ArgumentException){}catch(NotSupportedException){}catch(PathTooLongException){}
        }
        return null;
    }
    public static bool HasWebView() {
        const string key=@"\SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}";
        foreach(string path in new[]{@"HKEY_LOCAL_MACHINE"+key.Replace(@"\SOFTWARE\",@"\SOFTWARE\WOW6432Node\"),@"HKEY_CURRENT_USER"+key}){
            try{
                Version v;
                if(Version.TryParse(Registry.GetValue(path,"pv","") as string,out v)&&v.Major>=100)return true;
            }catch(Exception){}
        }
        return false;
    }
    string Run(string action,string folder=null) {
        if(String.IsNullOrEmpty(Command))throw new InvalidOperationException();
        var info=new ProcessStartInfo();
        info.WorkingDirectory=Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        info.UseShellExecute=false;
        info.CreateNoWindow=true;
        info.RedirectStandardOutput=info.RedirectStandardError=info.RedirectStandardInput=true;
        info.StandardOutputEncoding=info.StandardErrorEncoding=Encoding.UTF8;
        info.EnvironmentVariables["NO_COLOR"]="1";
        info.EnvironmentVariables["DISABLE_AUTOUPDATER"]="1";
        info.EnvironmentVariables["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"]="1";
        if(Command.EndsWith(".cmd",StringComparison.OrdinalIgnoreCase)){
            info.FileName=Path.Combine(Environment.SystemDirectory,"cmd.exe");
            info.EnvironmentVariables["GP_CLIENT"]=Command;
            info.EnvironmentVariables["GP_MARKET"]=folder??"";
            info.Arguments="/d /s /v:off /c \"\"%GP_CLIENT%\" plugin "+action+
                (folder==null?"":" \"%GP_MARKET%\"")+"\"";
        }else{
            info.FileName=Command;
            info.Arguments="plugin "+action+(folder==null?"":" \""+folder+"\"");
        }
        using(var p=Process.Start(info)){
            p.StandardInput.Close();
            var output=p.StandardOutput.ReadToEndAsync();
            var errors=p.StandardError.ReadToEndAsync();
            if(!p.WaitForExit(40000)){
                try{p.Kill();}catch(Exception){}
                throw new TimeoutException();
            }
            if(!output.Wait(3000)||!errors.Wait(3000)||p.ExitCode!=0)throw new InvalidOperationException();
            return output.Result;
        }
    }
    static string Normalize(string path){
        if(String.IsNullOrWhiteSpace(path))return "";
        if(path.StartsWith(@"\\?\"))path=path.Substring(4);
        if(path.Length<3||path[1]!=':'||path[2]!='\\'||path.Contains("\""))throw new ArgumentException();
        return Path.GetFullPath(path).TrimEnd('\\');
    }
    string Current(){
        var json=new JavaScriptSerializer();
        string raw=Run("marketplace list --json").Trim();
        object data=json.DeserializeObject(raw);
        var entries=(object[])(IsCodex?((Dictionary<string,object>)data)["marketplaces"]:data);
        foreach(Dictionary<string,object> entry in entries){
            if((string)entry["name"]!="personal-workbench-local")continue;
            string path=Normalize((string)entry[IsCodex?"root":"path"]);
            if(String.IsNullOrEmpty(path))throw new ArgumentException();
            return path;
        }
        return "";
    }
    // Never remove an unrelated or shared marketplace registration.
    bool Dedicated(string path){
        string manifest=Path.Combine(path,IsCodex?@".agents\plugins\marketplace.json":@".claude-plugin\marketplace.json");
        if(!File.Exists(manifest))return false;
        var json=new JavaScriptSerializer();
        var data=(Dictionary<string,object>)json.DeserializeObject(File.ReadAllText(manifest,Encoding.UTF8));
        var entries=(object[])data["plugins"];
        return (string)data["name"]=="personal-workbench-local" && entries.Length==1 &&
            (string)((Dictionary<string,object>)entries[0])["name"]=="personal-workbench" &&
            File.Exists(Path.Combine(path,"plugins","personal-workbench",IsCodex?".codex-plugin":".claude-plugin","plugin.json"));
    }
    void Add(string path){
        Run("marketplace add",path);
    }
    void Register(){
        Run(IsCodex?"add personal-workbench@personal-workbench-local":"install personal-workbench@personal-workbench-local");
    }
    public string Connect(string root){
        string previous="",market=Normalize(Path.Combine(root,"marketplace"));
        bool changed=false;
        try{
            if(!Dedicated(market)||!File.Exists(Path.Combine(market,"plugins","personal-workbench","core.path")))
                return Name+" 的插件文件不完整";
            previous=Current();
            if(!String.Equals(market,previous,StringComparison.OrdinalIgnoreCase)){
                if(previous!=""){
                    if(!Dedicated(previous))return Name+" 的同名来源无法核对，原设置已保留";
                    if(IsCodex)Run("marketplace remove personal-workbench-local");
                    changed=true;
                }
                Add(market);
            }
            Register();
            if(!String.Equals(market,Current(),StringComparison.OrdinalIgnoreCase))throw new InvalidOperationException();
            return null;
        }catch(Exception){
            if(changed){
                try{
                    string cur=Current();
                    if(IsCodex&&String.Equals(cur,market,StringComparison.OrdinalIgnoreCase))Run("marketplace remove personal-workbench-local");
                    if(cur==""||String.Equals(cur,market,StringComparison.OrdinalIgnoreCase)){
                        Add(previous);
                        Register();
                        return Name+" 更新失败，已重新接回旧版";
                    }
                }catch(Exception){}
            }
            return Name+" 未确认安装成功，请检查客户端命令行";
        }
    }
}
