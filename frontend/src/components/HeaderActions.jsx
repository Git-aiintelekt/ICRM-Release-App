import { useSyncExternalStore } from 'react';
import { createPortal } from 'react-dom';
import { getHeaderActionsPlace, onHeaderActionsPlace } from '../lib/headerActionsPlace';

// Shows a page's buttons in the menu on the left (SideMenu), or on narrow screens in the header row (SiteHeader).
export default function HeaderActions({ children }) {
  const place = useSyncExternalStore(onHeaderActionsPlace, getHeaderActionsPlace);
  return place && createPortal(children, place);
}
