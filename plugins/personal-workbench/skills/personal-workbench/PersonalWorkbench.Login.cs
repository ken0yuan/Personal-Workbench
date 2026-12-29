// Windows .NET Framework 4.8, x64. Only this short-lived sign-in process and
// the installed tunnel engine need UAC. No command interpreter or webview.
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Windows.Forms;
using System.Web.Script.Serialization;
using System.Collections.Generic;

[assembly: System.Reflection.AssemblyTitle("Personal Workbench · VPN")]
[assembly: System.Reflection.AssemblyVersion("1.14.0.0")]

internal static class Login {
    static string Hash(byte[] b) {
        using (var algo = SHA256.Create())
            return BitConverter.ToString(algo.ComputeHash(b)).Replace("-","").ToLowerInvariant();
    }
    static void Check(bool ok) {
        if (!ok) throw new InvalidDataException("VPN 配置或登录请求已变化，请刷新后重新连接。");
    }
    static bool Prompt(Process engine, string title, string endpoint, bool sms) {
        using(var form = new Form()) {
            form.Text = "Personal Workbench   ·   " + (sms ? "短信验证" : "VPN 登录");
            form.StartPosition = FormStartPosition.CenterScreen;
            form.Font = new Font("Microsoft YaHei UI",10);
            form.FormBorderStyle = FormBorderStyle.FixedDialog;
            form.MinimizeBox = form.MaximizeBox = false;
            form.ClientSize = new Size(436, sms?212:265);
            form.BackColor = Color.White;
            form.Controls.Add(new Label {Text=title+"   ·   "+endpoint, Left=24, Top=18, Width=390, Height=46, AutoEllipsis=true, UseMnemonic=false});
            int count = sms?1:2;
            var boxes = new TextBox[count];
            for (int i=0;i<count;i++){
                int top = 68 + i*48;
                form.Controls.Add(new Label {Text=sms?"验证码":i==0?"VPN 账号":"密码",Left=24,Top=top+3,Width=88});
                boxes[i] = new TextBox {Left=116,Top=top,Width=292,UseSystemPasswordChar=sms||i==1, MaxLength=sms?31:i==0?256:128};
                form.Controls.Add(boxes[i]);
            }
            var hint = new Label {Text=sms?"请在两分钟内输入短信验证码。":"登录信息仅发送给本机 VPN 引擎。", Left=24,Top=70+48*count,Width=390,ForeColor=Color.SlateGray};
            var ok = new Button {Text="确认",Width=94,Height=34,Left=314,Top=form.ClientSize.Height-54,BackColor=Color.RoyalBlue,ForeColor=Color.White,FlatStyle=FlatStyle.Flat};
            var cancel = new Button {Text="取消",Width=90,Height=34,Left=212,Top=ok.Top,DialogResult=DialogResult.Cancel};
            form.Controls.AddRange(new Control[]{hint,ok,cancel});
            form.AcceptButton=ok;
            form.CancelButton=cancel;
            ok.Click += delegate {
                for(int i=0;i<count;i++){
                    var value=boxes[i].Text;
                    if (value.Length==0 || (i==0 && value.Trim().Length==0) || Encoding.UTF8.GetByteCount(value)>(sms?31:i==0?256:128)){
                        hint.Text="请检查输入是否为空或过长。";
                        boxes[i].Focus();
                        return;
                    }
                }
                form.DialogResult=DialogResult.OK;
            };
            using(var timer = new Timer {Interval=500}){
                timer.Tick += delegate { if(engine.HasExited) form.Close(); };
                timer.Start();
                if (form.ShowDialog()!=DialogResult.OK) return false;
            }
            var pipe=engine.StandardInput.BaseStream;
            foreach(var box in boxes){
                byte[] buf=Encoding.UTF8.GetBytes(box.Text);
                box.Clear();
                try{
                    pipe.WriteByte((byte)(buf.Length>>8));
                    pipe.WriteByte((byte)buf.Length);
                    pipe.Write(buf,0,buf.Length);
                }finally{ Array.Clear(buf,0,buf.Length); }
            }
            pipe.Flush();
            return true;
        }
    }
    const string CompanyEngineHash="1dade3c7964f2bb1c99ba5c15af490d3d45e112a4f996122b34615560e13715e";
    static void Run(string[] args) {
        Check(args.Length==3 && Regex.IsMatch(args[0],@"\A[a-z][a-z0-9-]{0,23}\z"));
        bool company=args[1]=="company";
        string name=args[0];
        if(company) Check(Regex.IsMatch(name,@"\Acorp-[a-f0-9]{12}\z"));
        else Check(Regex.IsMatch(args[1],@"\Aapp-[A-Za-z0-9.-]{1,64}\z"));
        var bin=company?AppDomain.CurrentDomain.BaseDirectory:Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles),"UniVPN Desktop 2",args[1]);
        var exe=Path.Combine(bin,company?"PersonalWorkbench.Selective.exe":"UniVPN-Engine.exe");
        var local=Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        var file=company?Path.Combine(local,"GitPulse","Company",name,"profile.json"):
            Path.Combine(local,"UniVPN Desktop 2","profiles",name,"profile.json");
        if(company)Check(Hash(File.ReadAllBytes(exe))==CompanyEngineHash);
        Check(new FileInfo(file).Length<=65536 && File.Exists(exe));
        using(var locked=new FileStream(file,FileMode.Open,FileAccess.Read,FileShare.Read)){
            byte[] raw=new BinaryReader(locked).ReadBytes(65537);
            Check(Hash(raw)==args[2]);
            var cfg=new JavaScriptSerializer().Deserialize<Dictionary<string,object>>(Encoding.UTF8.GetString(raw).TrimStart('\uFEFF'));
            Check((string)cfg["name"]==name);
            var host=(string)cfg["gateway"];
            var scope=host.ToLowerInvariant()+"\n"+cfg["port"]+"\n"+((string)cfg["pin"]).ToLowerInvariant()+"\n"+cfg["id"];
            var identity=(company?"GitPulse Company/":"UniVPN Desktop 2/")+name+"/"+Hash(Encoding.UTF8.GetBytes(scope));
            var start = new ProcessStartInfo(exe,"connect-ui "+name) {
                WorkingDirectory=bin, UseShellExecute=false,CreateNoWindow=true,
                RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true,
                StandardOutputEncoding=Encoding.UTF8,StandardErrorEncoding=Encoding.UTF8
            };
            using(var p=Process.Start(start)){
                var detail=p.StandardError.ReadToEndAsync();
                bool login=false,sms=false;
                try {
                    string line;
                    while((line=p.StandardOutput.ReadLine())!=null) {
                        if(line=="ready") return;
                        if(line=="credentials "+identity && !login && !sms) login=true;
                        else if(line=="sms "+identity && !sms) sms=true;
                        else throw new InvalidDataException("未识别的VPN 登录请求。");
                        if(!Prompt(p,company?(string)cfg["label"]:name,host+":"+cfg["port"],sms)) {
                            if (!p.HasExited) {p.StandardInput.BaseStream.WriteByte(0);p.StandardInput.BaseStream.WriteByte(0);p.StandardInput.BaseStream.Flush();return;}
                            break;
                        }
                    }
                    p.WaitForExit();
                    if(p.ExitCode==21) return;
                    var msg=detail.Result.Trim();
                    throw new InvalidDataException(msg.Length==0?"登录未完成，请检查专线状态。":msg.Substring(0,Math.Min(msg.Length,420)));
                } finally { p.StandardInput.Close(); }
            }
        }
    }
    [STAThread] static int Main(string[] args) {
        Application.EnableVisualStyles();
        try { Run(args); return 0; }
        catch(Exception ex) {
            MessageBox.Show(ex.Message,"Personal Workbench · VPN 连接",MessageBoxButtons.OK,MessageBoxIcon.Warning);
            return 1;
        }
    }
}
