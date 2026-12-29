[Unit]
Description=OSCam %(kurz)s Softcam
After=network.target

[Service]
Type=forking
ExecStart=%(binary)s -b -c /etc/tuxbox/config
Restart=on-failure
RestartSec=5
KillSignal=SIGTERM
SuccessExitStatus=0 1 15 SIGTERM SIGKILL

[Install]
WantedBy=multi-user.target
