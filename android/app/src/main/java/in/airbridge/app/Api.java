package in.airbridge.app;

import android.net.Uri;
import org.json.JSONObject;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.security.cert.*;
import javax.net.ssl.*;

/** Pin every HTTPS connection to the certificate imported from the PC QR code. */
public final class Api {
    public final String base, pin;
    public volatile String token;
    private final SSLSocketFactory factory;
    public interface Progress { void update(long done, long total); }
    public Api(String base, String pin, String token) throws Exception {
        URI uri = new URI(base);
        if (!"https".equals(uri.getScheme()) || uri.getHost()==null || uri.getUserInfo()!=null)
            throw new IOException("Invalid PC address");
        if (!pin.matches("[a-fA-F0-9]{64}")) throw new IOException("Invalid certificate fingerprint");
        this.base=base; this.pin=pin.toLowerCase(java.util.Locale.ROOT); this.token=token;
        final String expected=this.pin;
        X509TrustManager trust=new X509TrustManager() {
            public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }
            public void checkClientTrusted(X509Certificate[] c,String a) throws CertificateException { throw new CertificateException("Not a client trust store"); }
            public void checkServerTrusted(X509Certificate[] chain,String auth) throws CertificateException {
                try {
                    if (chain.length==0) throw new CertificateException("No certificate");
                    String actual=hex(MessageDigest.getInstance("SHA-256").digest(chain[0].getEncoded()));
                    if (!MessageDigest.isEqual(actual.getBytes(StandardCharsets.US_ASCII),expected.getBytes(StandardCharsets.US_ASCII)))
                        throw new CertificateException("PC certificate changed. Pair again from your PC.");
                    chain[0].checkValidity();
                } catch (GeneralSecurityException e) { throw new CertificateException(e); }
            }
        };
        SSLContext context=SSLContext.getInstance("TLS");context.init(null,new TrustManager[]{trust},null);factory=context.getSocketFactory();
    }
    private static String hex(byte[] bytes) { StringBuilder out=new StringBuilder();for(byte b:bytes)out.append(String.format("%02x",b&255));return out.toString(); }
    public HttpsURLConnection open(String path,String method) throws IOException {
        if (!path.startsWith("/") || path.startsWith("//")) throw new IOException("Invalid path");
        HttpsURLConnection c=(HttpsURLConnection)new URL(base+path).openConnection();
        c.setSSLSocketFactory(factory);
        // Identity is the exact QR-pinned leaf certificate, not a public DNS name.
        c.setHostnameVerifier((host,session)->true);
        c.setInstanceFollowRedirects(false);c.setConnectTimeout(8000);c.setReadTimeout(15000);
        c.setRequestMethod(method);
        if (!token.isEmpty())c.setRequestProperty("Authorization","Bearer "+token);
        return c;
    }
    public void check(HttpsURLConnection c) throws IOException {
        int code=c.getResponseCode();
        if(code<200||code>=300) {
            String message="PC returned HTTP "+code;
            try(InputStream input=c.getErrorStream()) { if(input!=null)message=new JSONObject(new String(readBounded(input,65536),StandardCharsets.UTF_8)).optString("error",message); }
            catch(Exception ignored){}
            throw new IOException(message);
        }
    }
    public JSONObject json(String path,JSONObject body) throws Exception {
        HttpsURLConnection c=open(path,body==null?"GET":"POST");
        try {
            if(body!=null) {
                byte[] bytes=body.toString().getBytes(StandardCharsets.UTF_8);
                c.setDoOutput(true);c.setRequestProperty("Content-Type","application/json");c.setFixedLengthStreamingMode(bytes.length);
                try(OutputStream output=c.getOutputStream()){output.write(bytes);}
            }
            check(c);
            try(InputStream input=c.getInputStream()){return new JSONObject(new String(readBounded(input,2*1024*1024),StandardCharsets.UTF_8));}
        } finally {c.disconnect();}
    }
    private byte[] readBounded(InputStream in,int max) throws IOException {
        ByteArrayOutputStream out=new ByteArrayOutputStream();byte[] buffer=new byte[16384];int n;
        while((n=in.read(buffer))!=-1){if(out.size()+n>max)throw new IOException("Response too large");out.write(buffer,0,n);}return out.toByteArray();
    }
    public JSONObject upload(String name,File file,Progress progress) throws Exception {
        HttpsURLConnection c=open("/upload","POST");
        try {
            c.setDoOutput(true);c.setFixedLengthStreamingMode(file.length());c.setRequestProperty("X-Filename",Uri.encode(name));
            c.setRequestProperty("Content-Type","application/octet-stream");
            try(InputStream in=new FileInputStream(file);OutputStream out=c.getOutputStream()){copy(in,out,file.length(),progress);}
            check(c);
            try(InputStream in=c.getInputStream()){return new JSONObject(new String(readBounded(in,65536),StandardCharsets.UTF_8));}
        } finally {c.disconnect();}
    }
    public void download(String id,OutputStream output,long size,Progress progress) throws Exception {
        HttpsURLConnection c=open("/files/"+Uri.encode(id),"GET");
        try {check(c);try(InputStream input=c.getInputStream()){copy(input,output,size,progress);}}
        finally{c.disconnect();}
    }
    private void copy(InputStream input,OutputStream output,long total,Progress progress) throws IOException {
        byte[] buffer=new byte[262144];long done=0,last=0;int n;
        while((n=input.read(buffer))!=-1){output.write(buffer,0,n);done+=n;if(done-last>=1048576||done==total){progress.update(done,total);last=done;}}
        if(done!=total)throw new IOException("Transfer incomplete: "+done+" / "+total);
    }
}
