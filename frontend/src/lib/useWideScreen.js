import { useSyncExternalStore } from 'react';

// Wide enough for the menu on the left (SideMenu); narrower screens have it at the top (TopMenu and SiteHeader).
const query = window.matchMedia('(min-width: 1000px)');

const subscribe = (onChange) => {
  query.addEventListener('change', onChange);
  return () => query.removeEventListener('change', onChange);
};

export const useWideScreen = () => useSyncExternalStore(subscribe, () => query.matches);
