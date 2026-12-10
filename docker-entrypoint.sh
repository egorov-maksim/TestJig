#!/bin/sh
# Make the data folder writable for the app's user (Docker creates a bind-mounted
# ./data as root), then run the app as that user, not as root.
set -e
# First start: begin from the example (both jigs, CHANGE_ME credentials to fill in on Settings).
if [ ! -f /data/config.json ]; then
    cp /app/config.example.json /data/config.json
fi
if [ "$(id -u)" = "0" ]; then
    chown -R smartwing /data
    exec setpriv --reuid=smartwing --regid=smartwing --init-groups "$@"
fi
exec "$@"
