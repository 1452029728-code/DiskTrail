using System;
using System.IO;
using System.Diagnostics;
using System.Windows.Forms;
using System.Reflection;
[assembly:AssemblyTitle("盘迹 DiskTrail V14")]
[assembly:AssemblyVersion("14.0.0.0")]
class Launcher {
 [STAThread] static void Main(){
 try {
 string folder=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"app");
 string py=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"runtime","pythonw.exe");
 foreach(string asset in new[]{"reveal.py","style.css","ui.js","icons.js","drive.svg","mark.svg"})
  if(!File.Exists(Path.Combine(folder,asset)))throw new Exception("缺少界面文件，请完整解压 V14 软件包。");
 if(!File.Exists(Path.Combine(folder,"actions.py"))||!File.Exists(py)||!File.Exists(Path.Combine(folder,"server.py"))||!File.Exists(Path.Combine(folder,"ui.html"))||!File.Exists(Path.Combine(folder,"worker.py"))||!File.Exists(Path.Combine(folder,"catalog.py")))throw new Exception("请先完整解压软件包，并保留同目录的 app 和 runtime 文件夹。");
 ProcessStartInfo psi=new ProcessStartInfo(py,"-E -s -B server.py");
 psi.WorkingDirectory=folder;psi.UseShellExecute=false;psi.CreateNoWindow=true;
 Process p=Process.Start(psi);
 if(p.WaitForExit(250))throw new Exception("启动未完成，请检查 app 文件夹以及 Python 运行环境。");
 }catch(Exception e){MessageBox.Show(e.Message,"盘迹 DiskTrail V14");}
 }}

