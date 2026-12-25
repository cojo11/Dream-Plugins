[Unit]
Description=OSCam (%(paket)s) fuer DreamMediaCenter
After=network.target

[Service]
Type=forking
ExecStart=%(binary)s -b
Restart=on-failure
RestartSec=5
KillSignal=SIGTERM

[Install]
WantedBy=multi-user.target
