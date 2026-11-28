package in.airbridge.app;

import android.app.*;
import android.os.*;
import android.content.*;
import android.database.Cursor;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.media.*;
import android.media.session.*;
import android.media.session.MediaController;
import android.net.Uri;
import android.provider.OpenableColumns;
import android.provider.Settings;
import android.view.*;
import android.widget.*;
import com.google.zxing.integration.android.IntentIntegrator;
import com.google.zxing.integration.android.IntentResult;
import org.json.*;
import java.io.*;
import java.util.*;
import java.util.concurrent.*;

public class MainActivity extends Activity {
    private static final int PICK_FILE=41, SAVE_FILE=42;
    private final Handler handler=new Handler(Looper.getMainLooper());
    private final ExecutorService network=Executors.newSingleThreadExecutor();
    private final ExecutorService transfers=Executors.newSingleThreadExecutor();
    private volatile Api api;
    private volatile boolean active=false, polling=false;
    private long after=0;
    private String serverSession="";
    private LinearLayout root, fileBox;
    private TextView status, incoming, playerTitle;
    private EditText pairing, clip;
    private SurfaceView surface;
    private MediaPlayer player;
    private PinnedMediaSource source;
    private boolean prepared=false;
    private JSONArray files=new JSONArray();
    private String fileSignature="";
    private JSONObject pendingSave;
    private SeekBar seek;
    private SharedPreferences prefs;
    interface Work {void run() throws Exception;}

    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        prefs=getSharedPreferences("pairing",MODE_PRIVATE);
        buildUi();
        try {
            String base=prefs.getString("base","");
            if(!base.isEmpty())api=new Api(base,prefs.getString("pin",""),prefs.getString("token",""));
        } catch(Exception e){show("Pair again: "+e.getMessage());}
    }
    private int dp(int value){return (int)(getResources().getDisplayMetrics().density*value);}
    private GradientDrawable background(int color){GradientDrawable d=new GradientDrawable();d.setColor(color);d.setCornerRadius(dp(16));return d;}
    private TextView text(String content,int size){TextView t=new TextView(this);t.setText(content);t.setTextSize(size);t.setTextColor(Color.rgb(36,68,94));t.setPadding(0,dp(8),0,dp(8));return t;}
    private void heading(String value){root.addView(text(value,21));}
    private Button button(String title,Runnable run){Button b=new Button(this);b.setText(title);b.setAllCaps(false);b.setTextColor(Color.rgb(24,103,177));b.setBackgroundTintList(android.content.res.ColorStateList.valueOf(Color.rgb(218,237,255)));b.setOnClickListener(v->run.run());return b;}
    private void addButton(String title,Runnable run){root.addView(button(title,run));}
    private void controls(String[] titles,String[] actions,boolean pc){
        LinearLayout row=new LinearLayout(this);
        for(int i=0;i<titles.length;i++){final String action=actions[i];Button b=button(titles[i],()->{if(pc)pc(action,null);else control(action);});row.addView(b,new LinearLayout.LayoutParams(0,dp(55),1));}
        root.addView(row);
    }
    private void buildUi(){
        ScrollView scroll=new ScrollView(this);scroll.setFillViewport(true);
        root=new LinearLayout(this);root.setOrientation(LinearLayout.VERTICAL);root.setPadding(dp(20),dp(18),dp(20),dp(24));
        root.setBackground(new GradientDrawable(GradientDrawable.Orientation.TL_BR,new int[]{0xfff8fcff,0xffe4f2ff,0xffedf0ff}));
        scroll.addView(root);setContentView(scroll);
        // Respect system bars when running with Android 15 edge-to-edge enforcement.
        scroll.setOnApplyWindowInsetsListener((view,insets)->{android.graphics.Insets bars=insets.getInsets(WindowInsets.Type.systemBars());view.setPadding(bars.left,bars.top,bars.right,bars.bottom);return insets;});
        root.addView(text("☁ AirBridge",32));root.addView(text("Your devices, together. Locally.",15));
        status=text("Scan the QR shown by AirBridge on your PC.",14);root.addView(status);
        heading("🔗 Connect to your PC");
        pairing=new EditText(this);pairing.setHint("Paste airbridge:// pairing link");pairing.setSingleLine(true);root.addView(pairing);
        addButton("Scan PC QR",()->new IntentIntegrator(this).setDesiredBarcodeFormats(IntentIntegrator.QR_CODE).setPrompt("Scan the AirBridge QR on your own PC").setBeepEnabled(false).initiateScan());
        addButton("Pair using pasted link",()->pair(pairing.getText().toString().trim()));
        addButton("Forget this PC",()->new AlertDialog.Builder(this).setMessage("Forget this PC? Also revoke this phone in the desktop app to remove its access.").setPositiveButton("Forget",(d,w)->{api=null;prefs.edit().clear().apply();after=0;files=new JSONArray();renderFiles();releasePlayer();show("PC forgotten");}).setNegativeButton("Cancel",null).show());
        heading("📂 Shared files");
        addButton("Send a file to PC",()->{if(!connected())return;Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT);i.setType("*/*");i.addCategory(Intent.CATEGORY_OPENABLE);startActivityForResult(i,PICK_FILE);});
        fileBox=new LinearLayout(this);fileBox.setOrientation(LinearLayout.VERTICAL);root.addView(fileBox);
        root.addView(text("Tap a file to stream, save a copy or play it on your PC. Uploads use temporary cache space on your phone.",13));
        heading("📋 Clipboard & links");
        clip=new EditText(this);clip.setHint("Text to send to PC");clip.setMinLines(2);root.addView(clip);
        addButton("Paste phone clipboard",()->{ClipboardManager c=(ClipboardManager)getSystemService(CLIPBOARD_SERVICE);if(c.hasPrimaryClip())clip.setText(c.getPrimaryClip().getItemAt(0).coerceToText(this));});
        addButton("Send text to PC",()->{if(!connected())return;String value=clip.getText().toString();if(value.length()>16000){show("Maximum 16,000 characters");return;}Api client=api;work(network,()->{client.json("/clipboard",new JSONObject().put("text",value));show("Text sent to PC");});});
        incoming=text("Received text will appear here",15);incoming.setTextIsSelectable(true);root.addView(incoming);
        addButton("Copy received text",()->{((ClipboardManager)getSystemService(CLIPBOARD_SERVICE)).setPrimaryClip(ClipData.newPlainText("AirBridge",incoming.getText()));show("Copied");});
        heading("🎬 Phone player");
        playerTitle=text("Choose a shared audio or video file",14);root.addView(playerTitle);
        surface=new SurfaceView(this);root.addView(surface,new LinearLayout.LayoutParams(-1,dp(220)));
        surface.getHolder().addCallback(new SurfaceHolder.Callback(){
            public void surfaceCreated(SurfaceHolder h){if(player!=null)player.setDisplay(h);}
            public void surfaceChanged(SurfaceHolder h,int f,int w,int ht){}
            public void surfaceDestroyed(SurfaceHolder h){if(player!=null)player.setDisplay(null);}
        });
        seek=new SeekBar(this);root.addView(seek);
        seek.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener(){
            public void onProgressChanged(SeekBar b,int p,boolean user){if(user&&prepared&&player!=null)player.seekTo(p);}
            public void onStartTrackingTouch(SeekBar b){}
            public void onStopTrackingTouch(SeekBar b){}
        });
        controls(new String[]{"▶ Play","⏸ Pause","− Vol","+ Vol"},new String[]{"play","pause","volume-down","volume-up"},false);
        addButton("Close phone player",()->{releasePlayer();playerTitle.setText("Phone player closed");});
        heading("🎵 Control PC music");
        controls(new String[]{"⏮","▶","⏸","⏭"},new String[]{"previous","play","pause","next"},true);
        controls(new String[]{"− Volume","+ Volume"},new String[]{"volume-down","volume-up"},true);
        heading("⚙ Media access");
        root.addView(text("Optional: allow notification access so PC buttons can control other Android music apps. AirBridge does not transmit notifications. Close the AirBridge player to control another app.",13));
        addButton("Enable media access",()->startActivity(new Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS)));
        root.addView(text("Keep AirBridge open for incoming commands. Casting uses the desktop Cast tab and Android Wireless debugging. No cloud account is required.",13));
    }
    private boolean connected(){if(api==null){show("Pair a PC first");return false;}return true;}
    private void show(String message){runOnUiThread(()->status.setText(message));}
    private void work(ExecutorService executor,Work operation){executor.execute(()->{try{operation.run();}catch(Exception e){show("Error: "+e.getMessage());}});}
    private void pair(String uriText){
        try {
            Uri uri=Uri.parse(uriText);
            if(!"airbridge".equals(uri.getScheme())||!"pair".equals(uri.getHost()))throw new Exception("Use the QR or link from your PC");
            String host=uri.getQueryParameter("host"),port=uri.getQueryParameter("port"),pin=uri.getQueryParameter("pin"),code=uri.getQueryParameter("code");
            if(host==null||!host.matches("[0-9.]+")||port==null||!port.matches("[0-9]{1,5}")||pin==null||code==null)throw new Exception("Incomplete pairing link");
            Api candidate=new Api("https://"+host+":"+port,pin,"");
            new AlertDialog.Builder(this).setTitle("Pair with "+host+"?").setMessage("Only continue if this QR or link came from your own PC.\nCertificate: "+pin.substring(0,16)+"…")
                .setPositiveButton("Pair",(d,w)->work(network,()->{
                    JSONObject result=candidate.json("/pair",new JSONObject().put("code",code).put("name",Build.MANUFACTURER+" "+Build.MODEL));
                    candidate.token=result.getString("token");
                    runOnUiThread(()->{releasePlayer();api=candidate;after=0;files=new JSONArray();fileSignature="";prefs.edit().putString("base",candidate.base).putString("pin",candidate.pin).putString("token",candidate.token).apply();pairing.setText("");show("Paired successfully");});
                })).setNegativeButton("Cancel",null).show();
        }catch(Exception e){show(e.getMessage());}
    }
    @Override protected void onResume(){super.onResume();active=true;handler.removeCallbacks(poll);handler.post(poll);}
    @Override protected void onPause(){active=false;handler.removeCallbacks(poll);if(prepared&&player!=null)player.pause();super.onPause();}
    @Override protected void onDestroy(){active=false;handler.removeCallbacks(poll);releasePlayer();network.shutdownNow();transfers.shutdownNow();super.onDestroy();}
    private final Runnable poll=new Runnable(){public void run(){
        if(!active)return;
        if(api!=null&&!polling){
            polling=true;final Api client=api;final long cursor=after;
            network.execute(()->{
                try {
                    JSONObject data=client.json("/state?after="+cursor,null);
                    runOnUiThread(()->{
                        if(api!=client)return;
                        try{
                            String session=data.getString("session");
                            if(!session.equals(serverSession)){serverSession=session;after=0;}
                            files=data.getJSONArray("files");String signature=files.toString();
                            if(!signature.equals(fileSignature)){fileSignature=signature;renderFiles();}
                            if(active){
                                JSONArray events=data.getJSONArray("events");
                                for(int i=0;i<events.length();i++){
                                    JSONObject event=events.getJSONObject(i);long id=event.getLong("id");if(id<=after)continue;
                                    try{handleEvent(event);}catch(Exception e){show("Command failed: "+e.getMessage());}finally{after=id;}
                                }
                            }
                        }catch(Exception e){show(e.getMessage());}
                    });
                }catch(Exception e){show("Connection: "+e.getMessage());}
                finally{polling=false;}
            });
        }
        if(prepared&&player!=null){try{seek.setProgress(player.getCurrentPosition());}catch(IllegalStateException ignored){}}
        handler.postDelayed(this,1500);
    }};
    private void handleEvent(JSONObject event) throws Exception {
        switch(event.getString("kind")){
            case "clipboard":incoming.setText(event.getString("text"));show("New text from PC • Tap Copy received text");break;
            case "play-file":playFile(findFile(event.getString("file")));break;
            case "control":control(event.getString("action"));break;
        }
    }
    private JSONObject findFile(String id)throws Exception{for(int i=0;i<files.length();i++){JSONObject f=files.getJSONObject(i);if(f.getString("id").equals(id))return f;}throw new IOException("File no longer shared");}
    private void renderFiles(){
        fileBox.removeAllViews();
        for(int i=0;i<files.length();i++)try{
            JSONObject f=files.getJSONObject(i);Button b=button(f.getString("name")+" • "+String.format(Locale.ROOT,"%.1f MB",f.getLong("size")/1048576.0),()->fileMenu(f));fileBox.addView(b);
        }catch(JSONException ignored){}
        if(files.length()==0)fileBox.addView(text("No files shared yet. Add files on your PC or send one from this phone.",14));
    }
    private void fileMenu(JSONObject file){new AlertDialog.Builder(this).setTitle(file.optString("name")).setItems(new String[]{"Play on phone","Save a copy to phone","Play on PC"},(d,index)->{
        if(index==0)playFile(file);
        else if(index==1){pendingSave=file;Intent i=new Intent(Intent.ACTION_CREATE_DOCUMENT);i.setType(file.optString("type","application/octet-stream"));i.addCategory(Intent.CATEGORY_OPENABLE);i.putExtra(Intent.EXTRA_TITLE,file.optString("name"));startActivityForResult(i,SAVE_FILE);}
        else pc("play-file",file.optString("id"));
    }).show();}
    private void pc(String action,String file){if(!connected())return;Api client=api;work(network,()->{JSONObject data=new JSONObject().put("action",action);if(file!=null)data.put("file",file);client.json("/pc-control",data);show("Control sent to PC");});}
    private void playFile(JSONObject file){
        if(!connected())return;
        try{
            releasePlayer();source=new PinnedMediaSource(api,file.getString("id"),file.getLong("size"));
            player=new MediaPlayer();player.setAudioAttributes(new AudioAttributes.Builder().setContentType(AudioAttributes.CONTENT_TYPE_MOVIE).setUsage(AudioAttributes.USAGE_MEDIA).build());
            player.setDataSource(source);player.setDisplay(surface.getHolder());
            player.setOnPreparedListener(p->{prepared=true;seek.setMax(p.getDuration());p.start();show("Playing on phone");});
            player.setOnErrorListener((p,what,extra)->{show("Cannot play this file. Check its codec and PC connection.");releasePlayer();return true;});
            player.setOnCompletionListener(p->show("Playback finished"));
            playerTitle.setText(file.getString("name"));player.prepareAsync();
        }catch(Exception e){releasePlayer();show("Playback error: "+e.getMessage());}
    }
    private void releasePlayer(){prepared=false;if(player!=null){player.release();player=null;}if(source!=null){source.close();source=null;}}
    private void control(String action){
        try{
            AudioManager audio=(AudioManager)getSystemService(AUDIO_SERVICE);
            if(action.startsWith("volume-")){audio.adjustStreamVolume(AudioManager.STREAM_MUSIC,action.equals("volume-up")?AudioManager.ADJUST_RAISE:AudioManager.ADJUST_LOWER,AudioManager.FLAG_SHOW_UI);return;}
            if(prepared&&player!=null){if(action.equals("play"))player.start();else if(action.equals("pause"))player.pause();else show("This player has one file; close it for system playlist controls.");return;}
            MediaSessionManager manager=(MediaSessionManager)getSystemService(MEDIA_SESSION_SERVICE);
            List<MediaController> sessions=manager.getActiveSessions(new ComponentName(this,MediaAccessService.class));
            if(sessions.isEmpty()){show("No active music app found");return;}
            MediaController chosen=sessions.get(0);
            for(MediaController c:sessions)if(c.getPlaybackState()!=null&&c.getPlaybackState().getState()==PlaybackState.STATE_PLAYING){chosen=c;break;}
            MediaController.TransportControls controls=chosen.getTransportControls();
            switch(action){case "play":controls.play();break;case "pause":controls.pause();break;case "next":controls.skipToNext();break;case "previous":controls.skipToPrevious();break;}
        }catch(SecurityException e){show("Enable Media access to control other Android music apps");}
        catch(Exception e){show("Media control: "+e.getMessage());}
    }
    private Api.Progress progress(String name){return(done,total)->show(name+": "+(total==0?100:done*100/total)+"%");}
    @Override protected void onActivityResult(int request,int result,Intent data){
        IntentResult scan=IntentIntegrator.parseActivityResult(request,result,data);
        if(scan!=null){if(scan.getContents()!=null)pair(scan.getContents());return;}
        super.onActivityResult(request,result,data);
        if(result!=RESULT_OK||data==null||data.getData()==null)return;
        Uri uri=data.getData();Api client=api;if(client==null)return;
        if(request==PICK_FILE){
            work(transfers,()->{
                String name="phone-file";
                try(Cursor c=getContentResolver().query(uri,null,null,null,null)){
                    if(c!=null&&c.moveToFirst()){int n=c.getColumnIndex(OpenableColumns.DISPLAY_NAME);if(n>=0)name=c.getString(n);}
                }
                File temporary=File.createTempFile("airbridge-upload-",".part",getCacheDir());
                try{
                    show("Preparing "+name+" for upload…");
                    try(InputStream in=getContentResolver().openInputStream(uri);OutputStream out=new FileOutputStream(temporary)){
                        if(in==null)throw new IOException("Cannot open file");byte[] buffer=new byte[262144];long total=0;int n;
                        while((n=in.read(buffer))!=-1){total+=n;if(total>4L*1024*1024*1024)throw new IOException("Maximum upload is 4 GiB");out.write(buffer,0,n);}
                    }
                    client.upload(name,temporary,progress("Uploading "+name));show("File sent to PC");
                }finally{temporary.delete();}
            });
        }else if(request==SAVE_FILE&&pendingSave!=null){JSONObject file=pendingSave;pendingSave=null;work(transfers,()->{
            try(OutputStream out=getContentResolver().openOutputStream(uri,"w")){
                if(out==null)throw new IOException("Cannot save to this location");client.download(file.getString("id"),out,file.getLong("size"),progress("Downloading"));
            }catch(Exception e){try{android.provider.DocumentsContract.deleteDocument(getContentResolver(),uri);}catch(Exception ignored){}throw e;}
            show("File saved to your selected folder");
        });}
    }
}
