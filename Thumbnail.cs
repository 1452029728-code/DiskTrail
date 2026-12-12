using System;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Drawing.Imaging;
[ComImport,Guid("bcc18b79-ba16-442f-80c4-8a59c30c463b"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IFactory {
 [PreserveSig] int GetImage(Size size,uint flags,out IntPtr bitmap);
}
class Thumb {
 [DllImport("shell32.dll",CharSet=CharSet.Unicode,PreserveSig=true)]static extern int SHCreateItemFromParsingName(string name,IntPtr context,ref Guid guid,[MarshalAs(UnmanagedType.Interface)]out IFactory item);
 [DllImport("gdi32.dll")]static extern bool DeleteObject(IntPtr bitmap);
 [STAThread]static int Main(string[] args){
 try{
 var guid=typeof(IFactory).GUID;IFactory f;IntPtr h;
 if(args.Length!=1||SHCreateItemFromParsingName(args[0],IntPtr.Zero,ref guid,out f)!=0)return 1;
 if(f.GetImage(new Size(480,300),9,out h)!=0||h==IntPtr.Zero)return 2;
 try{using(Bitmap b=Bitmap.FromHbitmap(h)){b.Save(Console.OpenStandardOutput(),ImageFormat.Jpeg);}}finally{DeleteObject(h);}
 return 0;
 }catch{return 3;}
 }}
