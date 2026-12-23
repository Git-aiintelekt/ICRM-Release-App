// Tells this browser's other tabs that a release changed, so an open Release Notes page loads it again.
const NAME = 'release-manager-releases';

export function announceReleaseChange() {
  if ('BroadcastChannel' in window) {
    const channel = new BroadcastChannel(NAME);
    channel.postMessage('changed');
    channel.close();
  }
}

// Calls onChange when another tab announces one; returns the function that stops listening.
export function onReleaseChange(onChange) {
  if (!('BroadcastChannel' in window)) {
    return () => {};
  }
  const channel = new BroadcastChannel(NAME);
  channel.onmessage = onChange;
  return () => channel.close();
}
