using System;
using System.IO;
using System.IO.Compression;
using System.Drawing;
using System.Reflection;
using System.Diagnostics;
using System.Windows.Forms;
using System.Security.Cryptography;
using System.Threading.Tasks;
using System.Linq;
using System.Text;
using System.Collections.Generic;
[assembly: AssemblyTitle("Personal Workbench 插件安装")]
[assembly: AssemblyDescription("Personal Workbench for Windows x64")]
[assembly: AssemblyFileVersion("1.14.0.0")]
[assembly: AssemblyVersion("1.14.0.0")]

#if !MANAGER
internal static class Payload {
    internal static string Destination(string selected) {
        if (String.IsNullOrWhiteSpace(selected) || !Path.IsPathRooted(selected) ||
            selected.StartsWith(@"\") || selected.Length < 4 || selected[1]!=':' || (selected[2]!='\\' && selected[2]!='/'))
            throw new IOException("请选择本地磁盘上的新文件夹。");
        string target=Path.GetFullPath(selected).TrimEnd('\\');
        string disk=Path.GetPathRoot(target);
        if (target.Length<4 || new DriveInfo(disk).DriveType==DriveType.Network)
            throw new IOException("请选择本机磁盘上的独立目录。");
        if (target.Length>@MAX_DEST@) throw new IOException("目录名称过长，请选一个更短的安装路径。");
        if (File.Exists(target) || (Directory.Exists(target) && Directory.EnumerateFileSystemEntries(target).Any()))
            throw new IOException("此目录已有文件。请选择新的空目录，已有版本会保留。");
        return target;
    }
    internal static void Unpack(string selected,Action<int> report) {
        string target=Destination(selected);
        using (Stream data=typeof(Payload).Assembly.GetManifestResourceStream("PersonalWorkbench.lzma")) {
            if (data==null) throw new InvalidDataException("找不到安装文件。请重新下载安装包。");
            using(SHA256 sha=SHA256.Create()) {
                string actual=BitConverter.ToString(sha.ComputeHash(data)).Replace("-","");
                if (!String.Equals(actual,"@DIGEST@",StringComparison.OrdinalIgnoreCase))
                    throw new InvalidDataException("文件校验失败，请重新下载安装包。");
            }
            data.Position=0;
            using(var plain=new MemoryStream(@UNPACKED@)){
            var decoder=new SevenZip.Compression.LZMA.Decoder();
            byte[] props=new byte[5];
            if(data.Read(props,0,5)!=5)throw new InvalidDataException("安装文件不完整。");
            decoder.SetDecoderProperties(props);
            decoder.Code(data,plain,data.Length-5,@UNPACKED@,null);
            if(plain.Length!=@UNPACKED@)throw new InvalidDataException("解压不完整，请检查安装文件。");
            plain.Position=0;
            using(ZipArchive archive=new ZipArchive(plain,ZipArchiveMode.Read)) {
                long total=archive.Entries.Sum(e=>e.Length);
                if (new DriveInfo(Path.GetPathRoot(target)).AvailableFreeSpace<total+27L*1024*1024)
                    throw new IOException("可用空间不足，请换一个安装目录。");
                string prefix=target+Path.DirectorySeparatorChar;
                string[] paths=archive.Entries.Select(e=>Path.GetFullPath(Path.Combine(target,e.FullName))).ToArray();
                if (paths.Any(p=>!p.StartsWith(prefix,StringComparison.OrdinalIgnoreCase)||p.Length>248))
                    throw new IOException("请选择路径更短的本机目录。");
                DirectoryInfo d=Directory.CreateDirectory(target);
                if((d.Attributes&FileAttributes.ReparsePoint)!=0 || d.EnumerateFileSystemInfos().Any())
                    throw new IOException("请另选一个独立的本机空目录。");
                long done=0;int last=-1;
                byte[] buf=new byte[1024*256];
                for(int i=0;i<paths.Length;i++) {
                    string path=paths[i];
                    var sub=Directory.CreateDirectory(Path.GetDirectoryName(path));
                    if((sub.Attributes&FileAttributes.ReparsePoint)!=0) throw new IOException("请选择普通文件夹。");
                    using(Stream input=archive.Entries[i].Open())
                    using(FileStream output=new FileStream(path,FileMode.CreateNew,FileAccess.Write,FileShare.None,65536)) {
                        int read;
                        while((read=input.Read(buf,0,buf.Length))!=0){
                            output.Write(buf,0,read);
                            done+=read;int value=(int)(done*100/total);
                            if(value!=last){last=value;report(value);}
                        }
                        if (output.Length!=archive.Entries[i].Length)throw new InvalidDataException("安装文件不完整。");
                    }
                }
                string link=Path.Combine(target,@"marketplace\plugins\personal-workbench\core.path");
                using(var f=new FileStream(link,FileMode.CreateNew,FileAccess.Write,FileShare.None))
                using(var writer=new StreamWriter(f,new UTF8Encoding(false)))writer.Write(Path.Combine(target,"core"));
            }}
        }
    }
}
#endif
