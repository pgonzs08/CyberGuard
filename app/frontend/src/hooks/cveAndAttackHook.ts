import { useEffect, useMemo, useState } from 'react';
import { KNOWLEDGE_BASE } from '../assets/knowledgeData';
import type { KnowledgeItem } from '../assets/knowledgeData';

export function useCveAndAttackHook(initialItemId?: string | null) {
  const [catalog, setCatalog] = useState<KnowledgeItem[]>(KNOWLEDGE_BASE);
  const [selectedId, setSelectedId] = useState<string>('CVE-2024-21626');
  const [searchQuery, setSearchQuery] = useState('');
  const [filterType, setFilterType] = useState<'all' | 'cve' | 'attack'>('all');
  const [filterTag, setFilterTag] = useState<string>('all');
  const [isLookingUp, setIsLookingUp] = useState(false);
  const [lookupError, setLookupError] = useState<string | null>(null);

  const lookupThreatWithAi = async (query: string) => {
    const clean = query.trim();
    if (!clean) return;

    const existing = catalog.find((x) => x.id.toLowerCase() === clean.toLowerCase());
    if (existing) {
      setSelectedId(existing.id);
      return;
    }

    setIsLookingUp(true);
    setLookupError(null);
    try {
      const res = await fetch('/api/cve-lookup', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query: clean }),
      });
      const data = (await res.json()) as KnowledgeItem & { error?: string };
      if (!res.ok) {
        throw new Error(data.error || 'No se pudo consultar la ficha de amenaza.');
      }

      setCatalog((prev) => {
        if (prev.some((x) => x.id.toLowerCase() === data.id.toLowerCase())) {
          return prev;
        }
        return [data, ...prev];
      });
      setSelectedId(data.id);
    } catch (err: unknown) {
      setLookupError(err instanceof Error ? err.message : 'Error al consultar amenaza.');
    } finally {
      setIsLookingUp(false);
    }
  };

  useEffect(() => {
    if (!initialItemId) return;
    const match = catalog.find((x) => x.id.toLowerCase() === initialItemId.toLowerCase());
    if (match) {
      setSelectedId(match.id);
    } else {
      void lookupThreatWithAi(initialItemId);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialItemId]);

  const filteredItems = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return catalog.filter((item) => {
      if (filterType !== 'all' && item.kind !== filterType) return false;
      if (filterTag !== 'all' && item.tag !== filterTag) return false;
      if (!q) return true;
      return (
        item.id.toLowerCase().includes(q) ||
        item.title.toLowerCase().includes(q) ||
        item.summary.toLowerCase().includes(q) ||
        item.tag.toLowerCase().includes(q)
      );
    });
  }, [catalog, searchQuery, filterType, filterTag]);

  const selectedItem = useMemo(() => {
    return catalog.find((x) => x.id === selectedId) ?? catalog[0];
  }, [catalog, selectedId]);

  const selectOrLookupItem = (id: string) => {
    const match = catalog.find((x) => x.id.toLowerCase() === id.toLowerCase());
    if (match) {
      setSelectedId(match.id);
      setLookupError(null);
    } else {
      void lookupThreatWithAi(id);
    }
  };

  return {
    catalog,
    filteredItems,
    selectedItem,
    selectedId,
    setSelectedId,
    searchQuery,
    setSearchQuery,
    filterType,
    setFilterType,
    filterTag,
    setFilterTag,
    isLookingUp,
    lookupError,
    lookupThreatWithAi,
    selectOrLookupItem,
  };
}
