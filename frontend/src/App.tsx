/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  INITIAL_CONVERSATIONS
} from './assets/knowledgeData';
import type {
  PageRoute,
  Conversation
} from './assets/knowledgeData';
import type {
  Conversation as BackendConversation,
  ConversationSummary,
} from './model/datamodel';
import { HeroPage } from './pages/HeroPage';
import { CyberguardChatPage } from './pages/CyberguardChatPage';
import { CveAndAttackPage } from './pages/CveAndAttackPage';
import { ReportGeneratorPage } from './pages/ReportGeneratorPage';

const THEME_KEY = 'cyberguard_theme_v1';

function getRouteFromLocation(): { route: PageRoute; itemId: string | null } {
  const params = new URLSearchParams(window.location.search);
  const pageParam = params.get('page');
  const itemParam = params.get('item');

  if (pageParam === 'chat' || pageParam === 'cve' || pageParam === 'report') {
    return { route: pageParam, itemId: itemParam };
  }
  if (itemParam) {
    return { route: 'cve', itemId: itemParam };
  }
  return { route: 'hero', itemId: null };
}

export default function App() {
  const initialLocation = getRouteFromLocation();
  const [route, setRoute] = useState<PageRoute>(initialLocation.route);
  const [cveItemId, setCveItemId] = useState<string | null>(initialLocation.itemId);
  const [prefillChat, setPrefillChat] = useState<string | null>(null);

  const [backendSummaries, setBackendSummaries] = useState<ConversationSummary[]>([]);
  const [cachedConversations, setCachedConversations] = useState<Record<string, BackendConversation>>({});

  const [isDark, setIsDark] = useState<boolean>(() => {
    try {
      const saved = localStorage.getItem(THEME_KEY);
      if (saved === 'light') return false;
    } catch {
      // Ignore storage errors
    }
    return true;
  });

  useEffect(() => {
    const root = document.documentElement;
    if (isDark) {
      root.classList.add('dark');
    } else {
      root.classList.remove('dark');
    }
    try {
      localStorage.setItem(THEME_KEY, isDark ? 'dark' : 'light');
    } catch {
      // Ignore
    }
  }, [isDark]);

  useEffect(() => {
    const handlePopState = () => {
      const next = getRouteFromLocation();
      setRoute(next.route);
      setCveItemId(next.itemId);
    };
    window.addEventListener('popstate', handlePopState);
    return () => window.removeEventListener('popstate', handlePopState);
  }, []);

  const handleNavigate = useCallback(
    (nextRoute: PageRoute, itemId?: string, chatPrefill?: string) => {
      setRoute(nextRoute);
      setCveItemId(itemId ?? null);
      if (chatPrefill) {
        setPrefillChat(chatPrefill);
      }

      const url = new URL(window.location.href);
      if (nextRoute === 'hero') {
        url.searchParams.delete('page');
        url.searchParams.delete('item');
      } else {
        url.searchParams.set('page', nextRoute);
        if (nextRoute === 'cve' && itemId) {
          url.searchParams.set('item', itemId);
        } else {
          url.searchParams.delete('item');
        }
      }
      window.history.pushState({}, '', url.toString());
    },
    []
  );

  const toggleTheme = useCallback(() => {
    setIsDark((prev) => !prev);
  }, []);

  const handleConversationCached = useCallback((conv: BackendConversation) => {
    setCachedConversations((prev) => ({ ...prev, [conv.id]: conv }));
  }, []);

  // Alimenta ReportGeneratorPage con las conversaciones recuperadas del backend cuando estén disponibles
  const reportConversations: Conversation[] = useMemo(() => {
    if (backendSummaries.length === 0) {
      return INITIAL_CONVERSATIONS;
    }
    return backendSummaries.map((summary) => {
      const full = cachedConversations[summary.id];
      const msgs = full
        ? full.content.map((m) => ({
            id: m.id,
            role: (m.role === 'user' ? 'user' : 'agent') as 'user' | 'agent',
            author: m.role === 'user' ? 'Operador Red Team' : undefined,
            agent: m.role !== 'user' ? 'Agente CyberGuard' : undefined,
            text: m.content,
          }))
        : summary.last_msg
          ? [
              {
                id: summary.last_msg.id,
                role: (summary.last_msg.role === 'user' ? 'user' : 'agent') as 'user' | 'agent',
                text: summary.last_msg.content,
              },
            ]
          : [];

      return {
        id: summary.id,
        title: summary.name || `Auditoría ${summary.id}`,
        updated: summary.creation_date || 'Reciente',
        messages: msgs,
      };
    });
  }, [backendSummaries, cachedConversations]);

  if (route === 'chat') {
    return (
      <CyberguardChatPage
        onNavigate={handleNavigate}
        isDark={isDark}
        onToggleTheme={toggleTheme}
        prefillPrompt={prefillChat}
        onConsumePrefill={() => setPrefillChat(null)}
        onConversationsUpdated={setBackendSummaries}
        onConversationCached={handleConversationCached}
      />
    );
  }

  if (route === 'cve') {
    return (
      <CveAndAttackPage
        initialItemId={cveItemId}
        onNavigate={handleNavigate}
        isDark={isDark}
        onToggleTheme={toggleTheme}
      />
    );
  }

  if (route === 'report') {
    return (
      <ReportGeneratorPage
        conversations={reportConversations}
        onNavigate={handleNavigate}
        isDark={isDark}
        onToggleTheme={toggleTheme}
      />
    );
  }

  return (
    <HeroPage
      onNavigate={handleNavigate}
      isDark={isDark}
      onToggleTheme={toggleTheme}
    />
  );
}
