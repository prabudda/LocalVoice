using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;

// All output and disposal run on the form thread. Queue PCM before the previous
// phrase ends so Windows never renegotiates the endpoint between sentences.
sealed class Playback : IDisposable {
    [StructLayout(LayoutKind.Sequential,Pack=2)]
    struct Format {public ushort tag,channels;public int rate,bytes;public ushort align,bits,extra;}
    [StructLayout(LayoutKind.Sequential)]
    struct Header {public IntPtr data;public int length,recorded;public IntPtr user;public int flags,loops;public IntPtr next,reserved;}
    [DllImport("winmm")] static extern int waveOutOpen(out IntPtr h,int id,ref Format f,IntPtr cb,IntPtr instance,int flags);
    [DllImport("winmm")] static extern int waveOutPrepareHeader(IntPtr h,IntPtr p,int n);
    [DllImport("winmm")] static extern int waveOutWrite(IntPtr h,IntPtr p,int n);
    [DllImport("winmm")] static extern int waveOutReset(IntPtr h);
    [DllImport("winmm")] static extern int waveOutUnprepareHeader(IntPtr h,IntPtr p,int n);
    [DllImport("winmm")] static extern int waveOutClose(IntPtr h);
    readonly int size=Marshal.SizeOf(typeof(Header));
    readonly Queue<IntPtr> queue=new Queue<IntPtr>();
    readonly System.Windows.Forms.Timer timer=new System.Windows.Forms.Timer{Interval=45};
    IntPtr device;
    bool started;
    Exception failure;
    static void Check(int code){if(code!=0)throw new Exception("Audio output unavailable (Windows "+code+"). Check the default playback device.");}
    public Playback(){
        var f=new Format{tag=1,channels=1,rate=24000,bytes=48000,align=2,bits=16};
        Check(waveOutOpen(out device,-1,ref f,IntPtr.Zero,IntPtr.Zero,0));
        try{
            // Wake sleeping endpoints while the first phrase is synthesized.
            Add(new byte[14400],0);
            timer.Tick+=delegate{
                try{Collect();while(queue.Count<2)Add(new byte[3840],0);}
                catch(Exception e){failure=e;timer.Stop();}
            };
            timer.Start();
        }catch{Dispose();throw;}
    }
    void Add(byte[] buffer,int offset){
        int length=buffer.Length-offset;
        var p=Marshal.AllocHGlobal(size+length);
        Marshal.Copy(buffer,offset,p+size,length);
        Marshal.StructureToPtr(new Header{data=p+size,length=length},p,false);
        int code=waveOutPrepareHeader(device,p,size);
        if(code!=0){Marshal.FreeHGlobal(p);Check(code);}
        queue.Enqueue(p);
        Check(waveOutWrite(device,p,size));
    }
    void Collect(){
        while(queue.Count>0){
            var p=queue.Peek();
            var h=(Header)Marshal.PtrToStructure(p,typeof(Header));
            if((h.flags&1)==0)break;
            Check(waveOutUnprepareHeader(device,p,size));
            Marshal.FreeHGlobal(queue.Dequeue());
        }
    }
    public async Task Enqueue(Task<string> audio,Task previous,CancellationToken token){
        await previous;
        byte[] wav=Convert.FromBase64String(await audio);
        token.ThrowIfCancellationRequested();
        if(failure!=null)throw failure;
        if(wav.Length<=44||BitConverter.ToInt32(wav,24)!=24000||BitConverter.ToInt32(wav,36)!=0x61746164)
            throw new Exception("Unexpected Kokoro audio format.");
        if(started)Add(new byte[4320],0);
        started=true;
        Add(wav,44);
    }
    public async Task Drain(CancellationToken token){
        timer.Stop();
        while(queue.Count>0){token.ThrowIfCancellationRequested();Collect();if(queue.Count>0)await Task.Delay(15,token);}
    }
    public void Dispose(){
        timer.Dispose();
        if(device==IntPtr.Zero)return;
        waveOutReset(device);
        foreach(var p in queue)if(waveOutUnprepareHeader(device,p,size)==0)Marshal.FreeHGlobal(p);
        queue.Clear();waveOutClose(device);device=IntPtr.Zero;
    }
}
