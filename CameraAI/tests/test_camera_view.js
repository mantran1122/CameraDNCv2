// Exercise the shipped component without opening a real camera connection.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const timers = [];
const context = {
    window: {}, console,
    setTimeout: (fn, ms) => { timers.push({fn, ms}); return timers.length; },
    clearTimeout: () => {},
    setInterval: () => 1, clearInterval: () => {},
};
vm.createContext(context);
vm.runInContext(fs.readFileSync(require('node:path').join(__dirname, '../static/js/components/CameraView.js'), 'utf8'), context);
const view = Object.create(context.window.CameraView.prototype);
view.source = {type: 'mjpeg', channel: 11, url: '/api/stream/live/11'};
const html = view.buildMediaElement(view.source);
assert.match(html, /loading="lazy"/, 'Live image must not block document load');
const image = {naturalWidth: 0, isConnected: true};
view.container = {querySelector: sel => sel === '#camera-mjpeg-player' ? image : null};
let message = '';
view.showStatus = msg => {message = msg;};
view.hideStatus = () => {message = '';};
view.bindPlayerEvents();
assert.ok(message, 'Connection progress must be visible before the first frame');
timers.forEach(t => t.fn());
assert.ok(message, 'Missing frames must not silently turn into a black panel');
image.naturalWidth = 640;
image.onload();
assert.equal(message, '', 'A real frame must clear the status');
console.log('CameraView loading, no-frame status and recovery: PASS');
