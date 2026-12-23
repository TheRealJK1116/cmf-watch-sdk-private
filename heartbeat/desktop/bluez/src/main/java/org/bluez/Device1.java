package org.bluez;

import org.freedesktop.dbus.annotations.DBusInterfaceName;
import org.freedesktop.dbus.interfaces.DBusInterface;

@DBusInterfaceName("org.bluez.Device1")
public interface Device1 extends DBusInterface {
    void Connect();

    void Disconnect();
}
