import { useEffect, useState } from 'react';
import { getPublicProduct } from '../services/releaseService';

// What a public link shows: { label, latestVersion, robot }. The header, the page and the robot all need it: asked once
// per link. null until known, or when the link doesn't work.
const asked = new Map();

function ask(key) {
  if (!asked.has(key)) {
    asked.set(
      key,
      getPublicProduct(key).catch(() => {
        asked.delete(key); // the next page view tries again
        return null;
      })
    );
  }
  return asked.get(key);
}

// key: the link's key (null: the original link without one). enabled: false on the signed-in pages.
export function usePublicInfo(key, enabled = true) {
  const [info, setInfo] = useState(null);
  useEffect(() => {
    if (!enabled) return undefined;
    let current = true;
    ask(key).then((found) => current && setInfo(found));
    return () => {
      current = false;
    };
  }, [key, enabled]);
  return enabled ? info : null;
}
