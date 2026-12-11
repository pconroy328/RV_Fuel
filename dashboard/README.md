# RV Fuel Dashboard
Copy this directory into RV_Fuel/dashboard. Install the local browser MQTT library (one-time internet access):

    cd dashboard
    npm install --no-save --package-lock=false mqtt@5
    cp node_modules/mqtt/dist/mqtt.min.js .
    python3 -m http.server 8080 --bind 0.0.0.0

Open http://localhost:8080/?broker=ws://YOUR_BROKER:9001 in a browser. Replace YOUR_BROKER and 9001 with your actual WebSocket listener host and port. The default is the web server hostname, port 9001. MQTT TCP port 1883 is not a WebSocket listener. Use wss if serving HTTPS. No CDN is used at runtime. Keep node_modules and local broker configuration out of Git. The dashboard subscribes to RV/FUEL by default; topic can be overridden via URL query parameter.

Start rvfuel.py with simulated fuel and GPS as previously tested. The dashboard displays up to three ahead and two nearby suggestions. It clears recommendations on stale GPS and clears all values after 15 seconds without fresh service data. This assumes the service publishes every five seconds and clocks agree. Simulation is always marked. Distances and arrival fuel are estimates only.

The ahead heading reports total candidates. Show more expands the received list; use the monitor --limit option to transmit additional records. Review expanded results when parked.
