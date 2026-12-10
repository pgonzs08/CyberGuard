import React, { useEffect, useRef } from 'react';
import {
  PanelLeftOpen,
  FileOutput,
  Terminal,
  Bot,
  Send,
  Loader2,
  AlertCircle,
  Plus,
  RefreshCw,
} from 'lucide-react';
import type { PageRoute } from '../assets/knowledgeData';
import type { Conversation, ConversationSummary } from '../model/datamodel';
import { AppHeader } from '../components/AppHeader';
import { Sidebar } from '../components/Sidebar';
import { MarkdownMessage } from '../components/MarkdownMessage';
import { useCyberguardChatHook } from '../hooks/cyberguardChatHook';

interface CyberguardChatPageProps {
  onNavigate: (route: PageRoute, itemId?: string) => void;
  isDark: boolean;
  onToggleTheme: () => void;
  prefillPrompt?: string | null;
  onConsumePrefill?: () => void;
  onConversationsUpdated?: (list: ConversationSummary[]) => void;
  onConversationCached?: (conv: Conversation) => void;
}

export function CyberguardChatPage({
  onNavigate,
  isDark,
  onToggleTheme,
  prefillPrompt,
  onConsumePrefill,
  onConversationsUpdated,
  onConversationCached,
}: CyberguardChatPageProps) {
  const {
    drawerOpen,
    setDrawerOpen,
    conversations,
    activeId,
    activeConversation,
    composerText,
    setComposerText,
    showPreview,
    setShowPreview,
    isLoadingList,
    isLoadingConversation,
    isSending,
    errorMsg,
    setErrorMsg,
    refreshConversations,
    selectConversation,
    createNewConversation,
    sendMessage,
  } = useCyberguardChatHook({
    onConversationsUpdated,
    onConversationCached,
  });

  const streamEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (prefillPrompt) {
      setComposerText(prefillPrompt);
      onConsumePrefill?.();
    }
  }, [prefillPrompt, setComposerText, onConsumePrefill]);

  useEffect(() => {
    streamEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [activeConversation?.content.length, isSending]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    void sendMessage();
  };

  const canSend = !!activeConversation && !isSending && composerText.trim().length > 0;

  return (
    <div className="min-h-screen flex flex-col bg-light-surface dark:bg-dark-surface">
      <AppHeader
        activeRoute="chat"
        onNavigate={onNavigate}
        isDark={isDark}
        onToggleTheme={onToggleTheme}
        rightSlot={
          <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
            {conversations.length} CONVERSACIONES · BACKEND CONECTADO
          </span>
        }
      />

      <div className="flex-1 flex min-h-0">
        <Sidebar
          isOpen={drawerOpen}
          conversations={conversations}
          activeId={activeId}
          isLoadingList={isLoadingList}
          onClose={() => setDrawerOpen(false)}
          onNewChat={() => void createNewConversation()}
          onSelectConversation={selectConversation}
        />

        <main className="flex-1 flex flex-col min-w-0 bg-light-surface dark:bg-dark-surface">
          {/* Conversation Header */}
          <div className="px-gutter-lg py-gutter-md border-b border-light-outline-variant dark:border-dark-outline-variant flex items-center justify-between gap-gutter-md bg-light-surface-container-lowest/50 dark:bg-dark-surface-container-lowest/50">
            <div className="flex items-center gap-gutter-md min-w-0">
              {!drawerOpen && (
                <button
                  type="button"
                  onClick={() => setDrawerOpen(true)}
                  aria-label="Desplegar panel de conversaciones"
                  className="inline-flex items-center justify-center w-9 h-9 rounded-sm bg-light-surface-container dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high shrink-0 cursor-pointer"
                >
                  <PanelLeftOpen className="w-4 h-4" />
                </button>
              )}
              <div className="flex flex-col min-w-0">
                <h1 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface truncate">
                  {activeConversation?.name || 'Selecciona o crea una conversación'}
                </h1>
                <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant truncate">
                  {activeConversation?.creation_date
                    ? `${activeConversation.creation_date} · `
                    : ''}
                  FORMATO MARKDOWN · CITAS CVE &amp; MITRE ATT&amp;CK ENLAZADAS
                </span>
              </div>
            </div>

            <button
              type="button"
              onClick={() => onNavigate('report')}
              className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-sm bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface font-body text-label-lg hover:border-light-primary dark:hover:border-dark-primary transition-colors whitespace-nowrap shrink-0 cursor-pointer"
            >
              <FileOutput className="w-4 h-4 text-light-primary dark:text-dark-primary" aria-hidden="true" />
              <span>Enviar a Reporte</span>
            </button>
          </div>

          {/* Messages Stream */}
          <div className="flex-1 overflow-y-auto px-gutter-md md:px-gutter-lg py-gutter-lg flex flex-col gap-gutter-lg max-w-4xl w-full mx-auto">
            {isLoadingConversation && (
              <div className="p-gutter-lg rounded border bg-light-surface-container dark:bg-dark-surface-container border-light-outline-variant dark:border-dark-outline-variant flex items-center gap-gutter-sm text-light-primary dark:text-dark-primary">
                <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />
                <span className="font-mono text-label-sm">
                  CARGANDO HISTORIAL DE CONVERSACIÓN...
                </span>
              </div>
            )}

            {!isLoadingConversation && !activeConversation && !isLoadingList && (
              <div className="p-gutter-xl rounded border bg-light-surface-container dark:bg-dark-surface-container border-light-outline-variant dark:border-dark-outline-variant flex flex-col items-start gap-gutter-md my-auto">
                <h2 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">
                  Ninguna sesión seleccionada
                </h2>
                <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant max-w-prose">
                  Selecciona una conversación en la barra lateral o inicia una nueva auditoría para comenzar a interactuar con el backend.
                </p>
                <button
                  type="button"
                  onClick={() => void createNewConversation()}
                  className="inline-flex items-center gap-gutter-sm px-gutter-md py-gutter-xs rounded-sm bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary font-body text-label-lg hover:bg-light-primary-container dark:hover:bg-dark-primary-container transition-colors cursor-pointer"
                >
                  <Plus className="w-4 h-4" aria-hidden="true" />
                  <span>Nueva conversación</span>
                </button>
              </div>
            )}

            {activeConversation?.content.map((msg) => {
              const isUser = msg.role === 'user';

              return (
                <article
                  key={msg.id}
                  className={`p-gutter-lg rounded border flex flex-col gap-gutter-sm ${
                    isUser
                      ? 'bg-light-surface-container-high dark:bg-dark-surface-container-high border-light-outline-variant dark:border-dark-outline-variant ml-4 md:ml-8'
                      : 'bg-light-surface-container dark:bg-dark-surface-container border-light-outline-variant dark:border-dark-outline-variant mr-4 md:mr-8'
                  }`}
                >
                  <header className="flex items-center justify-between gap-gutter-sm">
                    <div className="flex items-center gap-gutter-sm">
                      <span
                        className={`w-6 h-6 rounded-full flex items-center justify-center ${
                          isUser
                            ? 'bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary'
                            : 'bg-light-tertiary-container dark:bg-dark-tertiary-container text-light-on-tertiary-container dark:text-dark-on-tertiary-container'
                        }`}
                      >
                        {isUser ? (
                          <Terminal className="w-3.5 h-3.5" aria-hidden="true" />
                        ) : (
                          <Bot className="w-3.5 h-3.5" aria-hidden="true" />
                        )}
                      </span>
                      <span
                        className={`font-mono text-label-sm ${
                          isUser
                            ? 'text-light-primary dark:text-dark-primary'
                            : 'text-light-tertiary dark:text-dark-tertiary'
                        }`}
                      >
                        {isUser ? 'Operador Red Team' : 'Agente CyberGuard'}
                      </span>
                    </div>

                    {msg.timetag && (
                      <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                        {msg.timetag}
                      </span>
                    )}
                  </header>

                  <MarkdownMessage
                    content={msg.content}
                    onCitationClick={(itemId) => onNavigate('cve', itemId)}
                  />
                </article>
              );
            })}

            {isSending && (
              <div className="p-gutter-lg rounded border bg-light-surface-container dark:bg-dark-surface-container border-light-outline-variant dark:border-dark-outline-variant mr-4 md:mr-8 flex items-center gap-gutter-sm text-light-tertiary dark:text-dark-tertiary">
                <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />
                <span className="font-mono text-label-sm">
                  PROCESANDO RESPUESTA DEL AGENTE...
                </span>
              </div>
            )}

            {errorMsg && (
              <div
                role="alert"
                className="p-gutter-md rounded-sm bg-light-error-container dark:bg-dark-error-container text-light-on-error-container dark:text-dark-on-error-container border border-light-error/40 dark:border-dark-error/40 flex flex-wrap items-center justify-between gap-gutter-md"
              >
                <div className="flex items-center gap-gutter-sm">
                  <AlertCircle className="w-4 h-4 shrink-0" aria-hidden="true" />
                  <span className="font-body text-body-md">{errorMsg}</span>
                </div>
                <div className="flex items-center gap-gutter-md shrink-0">
                  <button
                    type="button"
                    onClick={() => void refreshConversations()}
                    className="inline-flex items-center gap-1 font-mono text-label-sm underline cursor-pointer"
                  >
                    <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>Reintentar</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => setErrorMsg(null)}
                    className="font-mono text-label-sm underline cursor-pointer"
                  >
                    Cerrar
                  </button>
                </div>
              </div>
            )}

            <div ref={streamEndRef} />
          </div>

          {/* Markdown Composer */}
          <div className="border-t border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container-low dark:bg-dark-surface-container-low px-gutter-md md:px-gutter-lg py-gutter-md">
            <form onSubmit={handleSubmit} className="max-w-4xl mx-auto flex flex-col gap-gutter-sm">
              <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
                <div className="flex items-center gap-gutter-sm">
                  <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    REDACCIÓN EN MARKDOWN
                  </span>
                  <button
                    type="button"
                    onClick={() => setShowPreview((prev) => !prev)}
                    className="px-gutter-sm py-0.5 rounded-sm bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-primary dark:hover:text-dark-primary cursor-pointer"
                  >
                    {showPreview ? 'Ocultar vista previa' : 'Vista previa'}
                  </button>
                </div>
                <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Cita `CVE-XXXX-XXXX` o `TXXXX` para enlazar
                </span>
              </div>

              <div className="flex items-end gap-gutter-sm">
                <textarea
                  rows={3}
                  value={composerText}
                  onChange={(e) => setComposerText(e.target.value)}
                  disabled={!activeConversation || isSending}
                  onKeyDown={(e) => {
                    if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
                      e.preventDefault();
                      void sendMessage();
                    }
                  }}
                  placeholder={
                    activeConversation
                      ? 'Escribe instrucciones para los agentes en Markdown (ej. Analiza exposición de CVE-2024-21626 y mapea a T1059.001)...'
                      : 'Selecciona o crea una conversación para escribir...'
                  }
                  className="flex-1 px-gutter-md py-gutter-sm rounded-sm bg-light-surface-container-lowest dark:bg-dark-surface-container-lowest text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant font-mono text-mono-md placeholder:text-light-outline dark:placeholder:text-dark-outline focus:border-light-primary dark:focus:border-dark-primary focus:ring-1 focus:ring-accent focus:outline-none resize-y disabled:opacity-50"
                />
                <button
                  type="submit"
                  disabled={!canSend}
                  className="inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-gutter-sm rounded-sm bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary font-body text-label-lg hover:bg-light-primary-container dark:hover:bg-dark-primary-container transition-colors disabled:opacity-50 whitespace-nowrap shrink-0 cursor-pointer"
                >
                  <Send className="w-4 h-4" aria-hidden="true" />
                  <span>Enviar</span>
                </button>
              </div>

              {showPreview && (
                <div className="p-gutter-md rounded-sm bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-body-md">
                  <MarkdownMessage
                    content={composerText || '_Escribe Markdown para previsualizar..._'}
                    onCitationClick={(itemId) => onNavigate('cve', itemId)}
                  />
                </div>
              )}
            </form>
          </div>
        </main>
      </div>
    </div>
  );
}
