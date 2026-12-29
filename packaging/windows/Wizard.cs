using System;
using System.IO;
using System.Drawing;
using System.Diagnostics;
using System.Windows.Forms;
using System.Threading.Tasks;
using System.Linq;
using System.Collections.Generic;
internal sealed class Wizard:Form {
    static readonly Color Ink=Color.FromArgb(21,43,72), Faint=Color.FromArgb(83,106,137),
        Blue=Color.FromArgb(22,98,217), Soft=Color.FromArgb(239,246,255), Edge=Color.FromArgb(212,224,239);
    readonly Client[] clients={new Client(true),new Client(false)};
    readonly CheckBox[] select=new CheckBox[2];
    TextBox folder=new TextBox();
    Label title,desc,status,caption,note;
    Button choose,next,other;
    ProgressBar bar=new ProgressBar();
    bool applying,finished,repair;
    internal Action<string> copyCommand=Clipboard.SetText;
    string installed;
    Label AddLabel(string text,int x,int y,int w,int h,float size,bool bold,Color color) {
        var l=new Label { Text=text,ForeColor=color,Font=new Font("Microsoft YaHei UI",size,bold?FontStyle.Bold:FontStyle.Regular),
            Bounds=new Rectangle(x,y,w,h),TextAlign=ContentAlignment.MiddleLeft,UseMnemonic=false };
        Controls.Add(l);return l;
    }
    Button AddButton(string text,int x,int y,int w,int h,bool primary,EventHandler action) {
        var b=new Button {Text=text,Bounds=new Rectangle(x,y,w,h),FlatStyle=FlatStyle.Flat,BackColor=primary?Blue:Color.White,
            ForeColor=primary?Color.White:Ink,Cursor=Cursors.Hand,UseVisualStyleBackColor=false};
        b.FlatAppearance.BorderColor=primary?Blue:Edge;
        b.Click+=action;Controls.Add(b);return b;
    }
    void RenderCard(int i){
        var check=select[i];
        check.ForeColor=check.Checked?Blue:Ink;
        check.BackColor=check.Checked?Soft:Color.White;
        check.FlatAppearance.BorderColor=check.Checked?Blue:Edge;
        check.Text=(check.Checked?"✓  ":"○  ")+clients[i].Name+Environment.NewLine+
            (clients[i].Command==null?"未找到 CLI":clients[i].Invocation);
        if(next!=null&&!applying&&!finished)SetAction();
    }
    void SetAction(){
        bool some=select.Any(x=>x.Checked);
        next.Text=some?"安装插件":"仅安装工作台";
#if MANAGER
        next.Enabled=some;
        next.Text="接入所选客户端";
#endif
    }
    public Wizard() {
        SuspendLayout();
        Text="Personal Workbench  ·  插件安装";StartPosition=FormStartPosition.CenterScreen;
        BackColor=Color.White;FormBorderStyle=FormBorderStyle.FixedSingle;MaximizeBox=false;
        AutoScaleDimensions=new SizeF(96,96);AutoScaleMode=AutoScaleMode.Dpi;
        Font=new Font("Microsoft YaHei UI",10);
        ClientSize=new Size(640,474);
        Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        var image=new PictureBox{Image=Icon.ToBitmap(),Bounds=new Rectangle(36,27,36,36),SizeMode=PictureBoxSizeMode.StretchImage};
        Controls.Add(image);
        AddLabel("Personal Workbench",82,24,270,40,16,true,Ink);
        var ver=AddLabel("1.14.0   ·   Windows x64",354,27,250,34,9,false,Faint);
        ver.TextAlign=ContentAlignment.MiddleRight;
        title=AddLabel("从哪个客户端打开工作台？",32,79,575,44,18,true,Ink);
        desc=AddLabel("可多选。两个客户端共用一个工作台，首次调用会打开设置向导。",34,127,574,29,10,false,Faint);
        for(int k=0;k<2;k++){
            int i=k;
            var c=clients[i];
            var box=new CheckBox{Font=new Font("Microsoft YaHei UI",9),Appearance=Appearance.Button,FlatStyle=FlatStyle.Flat,TextAlign=ContentAlignment.MiddleCenter,
                Checked=c.Command!=null,Enabled=c.Command!=null,Bounds=new Rectangle(36+291*i,174,277,54),
                UseVisualStyleBackColor=false,Cursor=Cursors.Hand,AccessibleName=c.Name};
            box.FlatAppearance.CheckedBackColor=Soft;
            box.FlatAppearance.MouseOverBackColor=Color.FromArgb(232,243,255);
            box.CheckedChanged+=(s,e)=>RenderCard(i);
            select[i]=box;Controls.Add(box);RenderCard(i);
        }
        note=AddLabel(clients.All(c=>c.Command!=null)?"勾选的客户端会安装或更新工作台插件。已有账号和网络设置会保留。":
           "缺少 CLI？可稍后安装客户端命令行，再从安装目录运行「安装插件」。",34,237,576,31,9,false,Faint);
        caption=AddLabel("共享工作台位置",34,282,554,25,10,true,Ink);
        folder.Text=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"Programs","Personal Workbench","1.14.0");
        folder.SetBounds(36,316,461,31);folder.ForeColor=Ink;Controls.Add(folder);
        choose=AddButton("浏览…",509,312,94,35,false,Browse);
        bar.SetBounds(36,209,568,12);bar.Visible=false;Controls.Add(bar);
        status=AddLabel("使用系统 WebView2。工作台约占 85 MiB，两个代码平台的 CLI 按需下载。",34,352,574,40,9,false,Faint);
        next=AddButton("安装插件",449,407,154,41,true,Install);
        other=AddButton("取消",308,407,127,41,false,Secondary);
        if(!Client.HasWebView()){
            status.Text="未检测到可用的 WebView2。可先安装插件，打开窗口前请补齐运行时。";
            var link=new LinkLabel{Text="获取微软 WebView2 ↗",Bounds=new Rectangle(35,416,260,28),LinkColor=Blue};
            link.LinkClicked+=(s,e)=>{
                try{Process.Start(new ProcessStartInfo("https://developer.microsoft.com/microsoft-edge/webview2/#download"){UseShellExecute=true});}
                catch{MessageBox.Show("请在微软官网下载 WebView2 Evergreen 运行时。","Personal Workbench");}
            };
            Controls.Add(link);
        }
#if MANAGER
        folder.Text=AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
        folder.ReadOnly=true;folder.Width=568;choose.Visible=false;
        status.Text="此处只接入插件，不重复安装工作台。取消勾选不会卸载已有插件。";
#endif
        SetAction();AcceptButton=next;CancelButton=other;
        Shown+=(s,e)=>next.Focus();
        FormClosing+=(s,e)=>{if(applying)e.Cancel=true;};
        ResumeLayout(true);
    }
    void Browse(object sender,EventArgs args) {
        using(var picker=new FolderBrowserDialog()){
            picker.Description="选择父目录，将在其中新建 Personal Workbench 1.14.0 文件夹。";
            if(picker.ShowDialog(this)==DialogResult.OK)folder.Text=Path.Combine(picker.SelectedPath,"Personal Workbench 1.14.0");
        }
    }
    void Secondary(object s,EventArgs e){
        if(!finished){Close();return;}
        try{
            string name=repair?"PersonalWorkbench.Plugins.exe":"PersonalWorkbench.exe";
            Process.Start(new ProcessStartInfo(Path.Combine(installed,name)){UseShellExecute=false,WorkingDirectory=installed});
            Close();
        }catch{MessageBox.Show("请从安装目录启动 Personal Workbench。","Personal Workbench");}
    }
    async void Install(object sender,EventArgs args){
        if(finished){Close();return;}
        if(applying)return;
        var selected=clients.Where((c,i)=>select[i].Checked).ToList();
        try{
            installed=folder.Text.Trim();
#if !MANAGER
            installed=Payload.Destination(installed);
#endif
            applying=true;next.Enabled=other.Enabled=choose.Enabled=folder.Enabled=false;
            foreach(var box in select)box.Visible=false;
            note.Visible=false;
            bar.Visible=true;bar.Value=0;status.ForeColor=Faint;
            title.Text="正在准备 Personal Workbench";
            desc.Text="共享组件只安装一次。完成后，从对话中即可调用插件。";
#if !MANAGER
            status.Text="正在校验和解压安装包…";
            IProgress<int> progress=new Progress<int>(value=>{if(applying)bar.Value=value*60/100;});
            await Task.Run(()=>Payload.Unpack(installed,progress.Report));
#endif
            var connected=new List<Client>();
            var errors=new List<string>();
            foreach(var c in selected){
                status.Text="正在接入 "+c.Name+"…";
                var error=await Task.Run(()=>c.Connect(installed));
                if(error==null)connected.Add(c);else errors.Add(error);
                bar.Value+=40/selected.Count;
            }
            bar.Value=100;finished=true;repair=errors.Count>0;
            title.Text=repair?"工作台已就绪，插件需要检查":connected.Count>0?"现在可以从对话里打开工作台了":"工作台已安装";
            desc.Text=connected.Count>0?"重启已接入的客户端，打开新对话，输入下方命令。":"你可以先打开工作台，或稍后在安装目录中运行「安装插件」。";
            bar.Visible=false;choose.Visible=false;
            for(int i=0;i<connected.Count;i++){
                var c=connected[i];
                var text=select[i];
                text.AutoCheck=false; text.Checked=true; text.Enabled=true;
                text.AccessibleName="复制 "+c.Name+" 命令";
                text.Text=c.Name+Environment.NewLine+c.Invocation;
                text.Click+=(s,e)=>{try{copyCommand(c.Invocation);note.Text="已复制 "+c.Invocation;}catch{note.Text="请手动输入 "+c.Invocation;}};
                text.Visible=true;
            }
            if(connected.Count==0){
                select[0].Checked=false;select[0].Text="  PersonalWorkbench.exe";
                select[0].Enabled=false;select[0].Visible=true;
            }
            note.Visible=true;
            note.Text=connected.Count>0?"点击上方命令可复制。首次打开会引导你设置账号和网络。":"首次打开工作台时会引导你设置账号和网络。";
            folder.Enabled=true;folder.Width=568;folder.ReadOnly=true;
            folder.Select(0,0);caption.Text="共享目录  ·  请保留此文件夹";
            status.Text=repair?String.Join("。",errors):
                "若旧版工作台仍在运行，请先退出旧窗口。原有插件和个人配置会保留。";
            if(repair)status.ForeColor=Color.FromArgb(156,78,24);
            next.Text="完成";other.Text=repair?"重试接入":"打开工作台";CancelButton=null;
        }catch(Exception ex){
            title.Text="未完成安装";desc.Text="检查下面的提示后重试。";
            foreach(var box in select)box.Visible=true;
            folder.Enabled=choose.Enabled=true;note.Visible=true;bar.Visible=false;
            status.ForeColor=Color.FromArgb(165,53,31);
            status.Text=ex is IOException?ex.Message:"安装失败。请检查可用空间、目录权限和文件完整性，再选择新的空目录。";
        }finally{
            applying=false;next.Enabled=other.Enabled=true;
            if(!finished)SetAction();
        }
    }
    [STAThread] public static int Main(string[] args) {
#if !MANAGER
        if(args.Length==2&&args[0]=="--extract"){
            try{Payload.Unpack(args[1],value=>{});return 0;}
            catch(Exception){return 2;}
        }
#endif
        if(args.Length!=0)return 2;
        Application.EnableVisualStyles();Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new Wizard());return 0;
    }
}
