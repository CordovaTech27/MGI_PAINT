import { useEffect } from 'react';
import { useOutletContext } from 'react-router-dom';

export interface HeaderAction {
  id: string;
  label: string;
  onClick: () => void;
  variant?: 'primary' | 'accent';
  disabled?: boolean;
  title?: string;
}

export interface LayoutOutletContext {
  setHeaderActions: (actions: HeaderAction[]) => void;
}

/** Shows page-specific buttons in the top header while the page is mounted. Pass a memoised array. */
export function useHeaderActions(actions: HeaderAction[]) {
  const { setHeaderActions } = useOutletContext<LayoutOutletContext>();

  useEffect(() => {
    setHeaderActions(actions);
    return () => setHeaderActions([]);
  }, [actions, setHeaderActions]);
}
