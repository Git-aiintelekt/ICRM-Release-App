import { useState } from 'react';

// Something a click opens and closes; this browser remembers the choice (storage can be unavailable: then only for
// this visit). Returns [open, toggle].
export function usePanel(key, startsOpen = false) {
  const [open, setOpen] = useState(() => {
    try {
      const saved = localStorage.getItem(key);
      return saved === null ? startsOpen : saved === '1';
    } catch {
      return startsOpen;
    }
  });
  const toggle = () => {
    try {
      localStorage.setItem(key, open ? '0' : '1');
    } catch {
      // Not remembered.
    }
    setOpen(!open);
  };
  return [open, toggle];
}
