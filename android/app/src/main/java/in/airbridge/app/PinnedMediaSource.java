package in.airbridge.app;

import android.media.MediaDataSource;
import java.io.*;
import javax.net.ssl.HttpsURLConnection;

/** Seekable media over authenticated HTTPS, keeping certificate pinning intact. */
public final class PinnedMediaSource extends MediaDataSource {
    private final Api api;
    private final String id;
    private final long size;
    private long cacheStart=-1;
    private byte[] cache=new byte[0];
    private boolean closed=false;
    public PinnedMediaSource(Api api,String id,long size){this.api=api;this.id=id;this.size=size;}
    @Override public synchronized int readAt(long position,byte[] buffer,int offset,int length) throws IOException {
        if(closed)throw new IOException("Player closed");
        if(length==0)return 0;
        if(position>=size)return -1;
        if(position<0)throw new IOException("Invalid position");
        if(position<cacheStart||position>=cacheStart+cache.length){
            long end=Math.min(size-1,position+524287);
            HttpsURLConnection c=api.open("/files/"+id,"GET");c.setRequestProperty("Range","bytes="+position+"-"+end);
            try {
                api.check(c);
                if(c.getResponseCode()!=206)throw new IOException("Server did not honour media range");
                try(InputStream input=c.getInputStream()){int expected=(int)(end-position+1); cache=new byte[expected]; int done=0; while(done<expected){int n=input.read(cache,done,expected-done);if(n<0)throw new IOException("Incomplete media range");done+=n;}}
                if(cache.length!=end-position+1)throw new IOException("Incomplete media range");
                cacheStart=position;
            }finally{c.disconnect();}
        }
        int count=Math.min(length,cache.length-(int)(position-cacheStart));
        System.arraycopy(cache,(int)(position-cacheStart),buffer,offset,count);return count;
    }
    @Override public long getSize(){return size;}
    @Override public synchronized void close(){closed=true;cache=new byte[0];}
}
