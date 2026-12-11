import { useMemo, useState } from 'react';
import { PanelLeftClose, Plus, Search } from 'lucide-react';
import type { ConversationSummary } from '../model/datamodel';

interface SidebarProps {
  isOpen: boolean;
  conversations: ConversationSummary[];
  activeId: string;
  isLoadingList?: boolean;
  onClose: () => void;
  onNewChat: () => void;
  onSelectConversation: (id: string) => void;
}

export function Sidebar({
  isOpen,
  conversations,
  activeId,
  isLoadingList = false,
  onClose,
  onNewChat,
  onSelectConversation,
}: SidebarProps) {
  const [search, setSearch] = useState('');

  const filteredConversations = useMemo(() => {
    const query = search.trim().toLowerCase();
    if (!query) return conversations;
    return conversations.filter((c) => c.name.toLowerCase().includes(query));
  }, [conversations, search]);

  if (!isOpen) return null;

  return (
    <aside
      aria-label="Historial de conversaciones"
      className="w-72 shrink-0 bg-light-surface-container-low dark:bg-dark-surface-container-low border-r border-light-outline-variant dark:border-dark-outline-variant flex flex-col justify-between transition-all duration-drawer-toggle ease-drawer-toggle"
    >
      <div className="p-gutter-md flex flex-col gap-gutter-md overflow-y-auto flex-1 min-h-0">
        <div className="flex items-center justify-between gap-gutter-sm">
          <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
            CONVERSACIONES
          </span>
          <button
            type="button"
            onClick={onClose}
            aria-label="Contraer panel de conversaciones"
            className="inline-flex items-center justify-center w-8 h-8 rounded-sm bg-light-surface-container dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high cursor-pointer"
          >
            <PanelLeftClose className="w-4 h-4" />
          </button>
        </div>

        <button
          type="button"
          onClick={onNewChat}
          className="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-md py-gutter-sm rounded-sm bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary font-body text-label-lg hover:bg-light-primary-container dark:hover:bg-dark-primary-container transition-colors duration-state-change cursor-pointer"
        >
          <Plus className="w-4 h-4" aria-hidden="true" />
          <span>Nueva conversación</span>
        </button>

        {/* Buscador de conversaciones */}
        <div className="relative flex items-center">
          <Search
            className="w-3.5 h-3.5 absolute left-gutter-sm text-light-on-surface-variant dark:text-dark-on-surface-variant pointer-events-none"
            aria-hidden="true"
          />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Buscar conversaciones..."
            aria-label="Buscar conversaciones"
            className="w-full pl-8 pr-gutter-sm py-gutter-xs rounded-sm bg-light-surface-container-lowest dark:bg-dark-surface-container-lowest text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant font-mono text-label-sm placeholder:text-light-outline dark:placeholder:text-dark-outline focus:border-light-primary dark:focus:border-dark-primary focus:outline-none"
          />
        </div>

        {isLoadingList && conversations.length === 0 ? (
          <p className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant py-gutter-md text-center">
            Cargando conversaciones...
          </p>
        ) : filteredConversations.length === 0 ? (
          <p className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant py-gutter-md text-center">
            {search.trim() ? 'Sin resultados' : 'Aún no hay conversaciones'}
          </p>
        ) : (
          <ul className="flex flex-col gap-gutter-xs" aria-label="Lista de conversaciones">
            {filteredConversations.map((conv) => {
              const isActive = conv.id === activeId;
              return (
                <li key={conv.id}>
                  <button
                    type="button"
                    onClick={() => onSelectConversation(conv.id)}
                    className={`w-full text-left flex flex-col gap-0.5 px-gutter-sm py-gutter-sm rounded-sm border transition-colors cursor-pointer ${
                      isActive
                        ? 'bg-light-surface-container-high dark:bg-dark-surface-container-high border-light-primary/60 dark:border-dark-primary/60 text-light-on-surface dark:text-dark-on-surface'
                        : 'bg-transparent border-transparent hover:bg-light-surface-container dark:hover:bg-dark-surface-container text-light-on-surface-variant dark:text-dark-on-surface-variant'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-gutter-sm">
                      <span className="font-body text-body-md font-semibold truncate">
                        {conv.name || 'Sin título'}
                      </span>
                      <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums shrink-0">
                        {conv.creation_date}
                      </span>
                    </div>
                    <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant truncate">
                      {conv.last_msg ? conv.last_msg.content : 'Sin mensajes'}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </div>

      <div className="p-gutter-md border-t border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-gutter-xs">
        <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
          AGENTES ACTIVOS
        </span>
        <div className="flex flex-wrap gap-gutter-xs">
          <span className="px-gutter-sm py-0.5 rounded-sm bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-mono text-label-sm text-light-primary dark:text-dark-primary">
            Recon
          </span>
          <span className="px-gutter-sm py-0.5 rounded-sm bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-mono text-label-sm text-light-tertiary dark:text-dark-tertiary">
            Exploit
          </span>
          <span className="px-gutter-sm py-0.5 rounded-sm bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-mono text-label-sm text-light-on-surface dark:text-dark-on-surface">
            MITRE
          </span>
        </div>
      </div>
    </aside>
  );
}
