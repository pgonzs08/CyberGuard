import { useCallback, useState } from 'react';

export function useHeroHook() {
  const [coordsText, setCoordsText] = useState('TOPOLOGÍA ACTIVA · 46 NODOS');

  const handleCoordsChange = useCallback((nextCoords: string) => {
    setCoordsText(nextCoords);
  }, []);

  return {
    coordsText,
    handleCoordsChange,
  };
}
