package in.airbridge.app;

import android.service.notification.NotificationListenerService;
/** Android uses this explicit user-enabled grant to permit media session controls.
 * No notifications are read, stored or transmitted by AirBridge. */
public class MediaAccessService extends NotificationListenerService {}
