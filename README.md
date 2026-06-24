Installation Guide
=================================

  (Keep in mind you will need either a Raspberry Pi connected to a screen OR use VNC/RDP/Raspberry Pi Connect to show the screen in Windows.)

1. Copy PMS7003-Raspberry-Pi-Dashboard.zip to the Pi.

2. Open a terminal in the folder containing the ZIP. For example:
```
   cd ~/Downloads
```
3. Extract it:

   unzip PMS7003-Raspberry-Pi-Dashboard.zip

4. Enter the project folder:
```
   cd pms7003-dashboard
```
5. Install it and enable automatic startup:
   ```
   chmod +x install.sh
   sudo ./install.sh
   ```

6. Open the dashboard from any device on the same Wifi:
`
   http://raspberrypi.local:8000
`
If that address does not work, display the Pi's numeric IP address:
```
   hostname -I
```

Then open an address similar to:
`
   http://192.168.1.42:8000
`

AUTOMATIC STARTUP AFTER A PI REBOOT
-----------------------------------

The installer creates and enables a systemd service. After every Pi boot it:

- starts app.py automatically
- searches for the real PMS7003 USB serial connection;
- starts the web server on all network interfaces at port 8000;
- reconnects automatically if the USB sensor is temporarily disconnected; and
- restarts the application automatically if it crashes.

Test automatic startup with:
```
   sudo reboot
```
After the Pi reconnects to Wifi, open:
`
   http://raspberrypi.local:8000
`
Confirm that boot startup is enabled:
```
   systemctl is-enabled pms7003-dashboard
```
The result should be:
```
   enabled
```

SERVICE COMMANDS ON RASPBERRY PI


Check whether the dashboard is running:
```
   sudo systemctl status pms7003-dashboard
```
Watch live program and sensor messages:
```
   sudo journalctl -u pms7003-dashboard -f
```
Restart the dashboard:
```
   sudo systemctl restart pms7003-dashboard
```
Stop the dashboard:
```
   sudo systemctl stop pms7003-dashboard
```
Start it again:
```
   sudo systemctl start pms7003-dashboard
```
Disable automatic startup and stop it:
```
   sudo systemctl disable --now pms7003-dashboard
```
Enable automatic startup again:
```
   sudo systemctl enable --now pms7003-dashboard
```
The Pi stores CSV recordings here:
```
   /var/lib/pms7003-dashboard/
```
