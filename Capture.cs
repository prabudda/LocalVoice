using System;
using System.IO;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Collections.Generic;

sealed class Capture : IDisposable {
    [StructLayout(LayoutKind.Sequential,Pack=2)]
    struct Format {public ushort tag,channels;public int rate,bytes;public ushort align,bits,extra;}
    [StructLayout(LayoutKind.Sequential)]
    struct Header {public IntPtr data;public int length,recorded;public IntPtr user;public int flags,loops;public IntPtr next,reserved;}
    [DllImport("winmm")] static extern int waveInOpen(out IntPtr h,int id,ref Format f,IntPtr cb,IntPtr instance,int flags);
    [DllImport("winmm")] static extern int waveInPrepareHeader(IntPtr h,IntPtr p,int n);
    [DllImport("winmm")] static extern int waveInAddBuffer(IntPtr h,IntPtr p,int n);
    [DllImport("winmm")] static extern int waveInStart(IntPtr h);
    [DllImport("winmm")] static extern int waveInReset(IntPtr h);
    [DllImport("winmm")] static extern int waveInUnprepareHeader(IntPtr h,IntPtr p,int n);
    [DllImport("winmm")] static extern int waveInClose(IntPtr h);
    IntPtr device;
    readonly int size=Marshal.SizeOf(typeof(Header));
    readonly List<IntPtr> buffers=new List<IntPtr>();
    readonly List<byte> audio=new List<byte>();
    int index,loud,quiet; double noise=30; bool paused;
    public int Level;
    public bool Speaking {get{return loud>=3;}}
    static void Check(int code){if(code!=0)throw new Exception("Microphone unavailable (Windows "+code+"). Check the default input.");}
    public Capture(){
        var f=new Format{tag=1,channels=1,rate=16000,bytes=32000,align=2,bits=16};
        Check(waveInOpen(out device,-1,ref f,IntPtr.Zero,IntPtr.Zero,0));
        try{
            for(int i=0;i<24;i++){
                IntPtr p=Marshal.AllocHGlobal(size+1600);
                buffers.Add(p);
                Marshal.StructureToPtr(new Header{data=p+size,length=1600},p,false);
                Check(waveInPrepareHeader(device,p,size));
                Check(waveInAddBuffer(device,p,size));
            }
            Check(waveInStart(device));
        }catch{Dispose();throw;}
    }
    public void Pause(){
        if(paused)return;
        Check(waveInReset(device));
        paused=true;
        audio.Clear();index=loud=quiet=Level=0;
    }
    public void Resume(){
        if(!paused)return;
        foreach(var p in buffers)Check(waveInAddBuffer(device,p,size));
        Check(waveInStart(device));
        paused=false;
    }
    public byte[] Poll(){
        for(int i=0;i<buffers.Count;i++){
            var p=buffers[index];
            var h=(Header)Marshal.PtrToStructure(p,typeof(Header));
            if((h.flags&1)==0)break;
            var b=new byte[h.recorded];Marshal.Copy(h.data,b,0,b.Length);
            Check(waveInAddBuffer(device,p,size));index=(index+1)%buffers.Count;
            double sum=0;
            for(int j=0;j+1<b.Length;j+=2){double v=BitConverter.ToInt16(b,j);sum+=v*v;}
            Level=(int)Math.Sqrt(sum/800);
            audio.AddRange(b);
            double threshold=Math.Max(65,noise*2.7);
            if(Level>(Speaking?threshold*.65:threshold)){loud++;quiet=0;}
            else{
                quiet++;
                if(!Speaking)noise=noise*.94+Math.Min(120,Level)*.06;
            }
            if(!Speaking && quiet>4)loud=0;
            if(!Speaking && audio.Count>28800)audio.RemoveRange(0,audio.Count-28800);
            if((Speaking && quiet>=16)||audio.Count>=960000)return audio.ToArray();
        }
        return null;
    }
    public void Dispose(){
        if(device==IntPtr.Zero)return;
        waveInReset(device);
        foreach(var p in buffers)if(waveInUnprepareHeader(device,p,size)==0)Marshal.FreeHGlobal(p);
        waveInClose(device);device=IntPtr.Zero;
    }
    public static string Decode(byte[] pcm){
        using(var stream=new MemoryStream())
        using(var w=new BinaryWriter(stream)){
            w.Write(0x46464952);w.Write(36+pcm.Length);w.Write(0x45564157);w.Write(0x20746d66);
            w.Write(16);w.Write(65537);w.Write(16000);w.Write(32000);w.Write(1048578);
            w.Write(0x61746164);w.Write(pcm.Length);w.Write(pcm);
            return Transcribe(stream.ToArray());
        }
    }
    public static string Transcribe(byte[] wav){
        var dir=AppDomain.CurrentDomain.BaseDirectory;
        string hints=Path.Combine(dir,"vocabulary.txt");
        string prompt="";
        if(File.Exists(hints)){
            string words=System.Text.RegularExpressions.Regex.Replace(File.ReadAllText(hints),@"[^a-zA-Z0-9 ,.'-]"," ");
            if(words.Trim().Length>0)prompt=" --prompt \""+words.Substring(0,Math.Min(240,words.Length))+"\"";
        }
        var info=new ProcessStartInfo(Path.Combine(dir,@"speech\Release\whisper-cli.exe"),"-m speech/small.en.bin -bs 4 -bo 4 -nt -np -otxt -of - -l en -t 6 -f -"+prompt){
            WorkingDirectory=dir,UseShellExecute=false,RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true,CreateNoWindow=true};
        using(var proc=Process.Start(info)){
            var output=proc.StandardOutput.ReadToEndAsync();var errors=proc.StandardError.ReadToEndAsync();
            using(var input=proc.StandardInput.BaseStream)input.Write(wav,0,wav.Length);
            if(!proc.WaitForExit(45000)){proc.Kill();throw new Exception("Whisper timed out.");}
            if(proc.ExitCode!=0)throw new Exception("Whisper failed. "+errors.Result);
            return output.Result.Trim();
        }
    }
}

