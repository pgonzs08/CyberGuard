import { Copy, Check, Sparkles, Loader2, AlertCircle } from 'lucide-react';
import type { Conversation, PageRoute, ReportStyle } from '../assets/knowledgeData';
import { AppHeader } from '../components/AppHeader';
import { useReportGeneratorHook } from '../hooks/reportGeneratorHook';

interface ReportGeneratorPageProps {
  conversations: Conversation[];
  onNavigate: (route: PageRoute, itemId?: string) => void;
  isDark: boolean;
  onToggleTheme: () => void;
}

const STYLE_OPTIONS: ReportStyle[] = ['Ejecutivo', 'Técnico', 'Cumplimiento'];

export function ReportGeneratorPage({
  conversations,
  onNavigate,
  isDark,
  onToggleTheme,
}: ReportGeneratorPageProps) {
  const {
    conversationSources,
    selectedConvIds,
    toggleConversation,
    reportTitle,
    setReportTitle,
    selectedStyle,
    setSelectedStyle,
    infoOptions,
    toggleInfoOption,
    activeConvs,
    totalFindings,
    uniqueCves,
    uniqueTactics,
    narrative,
    showExec,
    showCve,
    showMitre,
    showRem,
    copied,
    copyMarkdown,
    isSynthesizing,
    synthesisError,
    synthesizeWithAi,
  } = useReportGeneratorHook(conversations);

  return (
    <div className="min-h-screen flex flex-col bg-light-surface dark:bg-dark-surface">
      <AppHeader
        activeRoute="report"
        onNavigate={(route, itemId) => onNavigate(route, itemId)}
        isDark={isDark}
        onToggleTheme={onToggleTheme}
        rightSlot={
          <span className="font-mono text-label-sm text-light-primary dark:text-dark-primary tabular-nums">
            {selectedConvIds.size} SESIONES SELECCIONADAS
          </span>
        }
      />

      <main className="flex-1 max-w-7xl w-full mx-auto px-gutter-lg py-gutter-lg grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start">
        {/* Left Column: Conversations, Style & Content Options */}
        <section className="lg:col-span-5 flex flex-col gap-gutter-lg">
          {/* 1. Select Conversations */}
          <div className="p-gutter-lg rounded bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-gutter-md">
            <header className="flex items-center justify-between">
              <h1 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">
                1. Conversaciones fuente
              </h1>
              <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                MULTI-SELECCIÓN
              </span>
            </header>

            <div className="flex flex-col gap-gutter-sm">
              {conversationSources.map((c) => {
                const checked = selectedConvIds.has(c.id);
                const tags = [...c.cves, ...c.tactics].join(', ');
                return (
                  <label
                    key={c.id}
                    className={`p-gutter-md rounded-sm border flex items-center gap-gutter-md cursor-pointer transition-colors ${
                      checked
                        ? 'bg-light-surface-container-high dark:bg-dark-surface-container-high border-light-primary/60 dark:border-dark-primary/60'
                        : 'bg-light-surface-container-lowest dark:bg-dark-surface-container-lowest border-light-outline-variant dark:border-dark-outline-variant'
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleConversation(c.id)}
                      className="rounded-sm border-light-outline dark:border-dark-outline text-light-primary dark:text-dark-primary bg-transparent focus:ring-accent"
                    />
                    <div className="flex-1 flex flex-col gap-gutter-xs min-w-0">
                      <div className="flex items-center justify-between gap-gutter-sm">
                        <span className="font-title text-title-md text-light-on-surface dark:text-dark-on-surface truncate">
                          {c.title}
                        </span>
                        <span className="font-mono text-label-sm text-light-primary dark:text-dark-primary tabular-nums shrink-0">
                          {c.findings} hallazgos
                        </span>
                      </div>
                      <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant truncate">
                        {c.date}
                        {tags ? ` · ${tags}` : ''}
                      </span>
                    </div>
                  </label>
                );
              })}
            </div>
          </div>

          {/* 2. Style Options */}
          <div className="p-gutter-lg rounded bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-gutter-md">
            <h2 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">
              2. Estilo del informe
            </h2>

            <label className="flex flex-col gap-gutter-xs">
              <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Título del documento
              </span>
              <input
                type="text"
                value={reportTitle}
                onChange={(e) => setReportTitle(e.target.value)}
                className="w-full px-gutter-md py-gutter-sm rounded-sm bg-light-surface-container-lowest dark:bg-dark-surface-container-lowest text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant font-body text-body-md focus:border-light-primary dark:focus:border-dark-primary focus:ring-1 focus:ring-accent focus:outline-none"
              />
            </label>

            <div className="flex flex-col gap-gutter-xs">
              <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Plantilla y tono
              </span>
              <div className="grid grid-cols-3 gap-gutter-xs">
                {STYLE_OPTIONS.map((opt) => {
                  const active = opt === selectedStyle;
                  return (
                    <button
                      key={opt}
                      type="button"
                      onClick={() => setSelectedStyle(opt)}
                      className={`px-gutter-sm py-gutter-sm rounded-sm border font-body text-label-lg transition-colors whitespace-nowrap cursor-pointer ${
                        active
                          ? 'bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary border-light-primary dark:border-dark-primary'
                          : 'bg-light-surface-container-lowest dark:bg-dark-surface-container-lowest text-light-on-surface dark:text-dark-on-surface border-light-outline-variant dark:border-dark-outline-variant hover:border-light-primary dark:hover:border-dark-primary'
                      }`}
                    >
                      {opt}
                    </button>
                  );
                })}
              </div>
            </div>
          </div>

          {/* 3. Information Displayed Options */}
          <div className="p-gutter-lg rounded bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-gutter-md">
            <h2 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">
              3. Información mostrada
            </h2>
            <div className="flex flex-col gap-gutter-sm">
              {infoOptions.map((opt) => (
                <label
                  key={opt.id}
                  className="flex items-center justify-between gap-gutter-md p-gutter-sm rounded-sm bg-light-surface-container-lowest dark:bg-dark-surface-container-lowest border border-light-outline-variant dark:border-dark-outline-variant cursor-pointer"
                >
                  <span className="font-body text-body-md text-light-on-surface dark:text-dark-on-surface">
                    {opt.label}
                  </span>
                  <input
                    type="checkbox"
                    checked={opt.checked}
                    onChange={() => toggleInfoOption(opt.id)}
                    className="rounded-sm border-light-outline dark:border-dark-outline text-light-primary dark:text-dark-primary bg-transparent focus:ring-accent"
                  />
                </label>
              ))}
            </div>
          </div>
        </section>

        {/* Right Column: Live Report Preview */}
        <section className="lg:col-span-7 flex flex-col gap-gutter-md">
          <div className="flex flex-wrap items-center justify-between gap-gutter-md">
            <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              VISTA PREVIA EN TIEMPO REAL
            </span>
            <div className="flex items-center gap-gutter-sm">
              <button
                type="button"
                onClick={() => void synthesizeWithAi()}
                disabled={activeConvs.length === 0 || isSynthesizing}
                className="inline-flex items-center gap-gutter-sm px-gutter-md py-gutter-xs rounded-sm bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface font-body text-label-lg hover:border-light-primary dark:hover:border-dark-primary transition-colors whitespace-nowrap shrink-0 cursor-pointer disabled:opacity-50"
              >
                {isSynthesizing ? (
                  <Loader2 className="w-4 h-4 animate-spin text-light-primary dark:text-dark-primary" aria-hidden="true" />
                ) : (
                  <Sparkles className="w-4 h-4 text-light-primary dark:text-dark-primary" aria-hidden="true" />
                )}
                <span>Sintetizar con IA</span>
              </button>

              <button
                type="button"
                onClick={() => void copyMarkdown()}
                disabled={activeConvs.length === 0}
                className="inline-flex items-center gap-gutter-sm px-gutter-md py-gutter-xs rounded-sm bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary font-body text-label-lg hover:bg-light-primary-container dark:hover:bg-dark-primary-container transition-colors whitespace-nowrap shrink-0 cursor-pointer disabled:opacity-50"
              >
                {copied ? (
                  <Check className="w-4 h-4" aria-hidden="true" />
                ) : (
                  <Copy className="w-4 h-4" aria-hidden="true" />
                )}
                <span>{copied ? '¡Copiado!' : 'Copiar Markdown'}</span>
              </button>
            </div>
          </div>

          {synthesisError && (
            <div
              role="alert"
              className="p-gutter-sm rounded-sm bg-light-error-container dark:bg-dark-error-container text-light-on-error-container dark:text-dark-on-error-container flex items-center gap-gutter-sm font-body text-body-md"
            >
              <AlertCircle className="w-4 h-4 shrink-0" aria-hidden="true" />
              <span>{synthesisError}</span>
            </div>
          )}

          <article className="p-gutter-xl rounded bg-light-surface-container-lowest dark:bg-dark-surface-container-lowest border border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-gutter-lg">
            {activeConvs.length === 0 ? (
              <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Selecciona al menos una conversación en el panel izquierdo para generar la vista previa del informe.
              </p>
            ) : (
              <>
                <header className="pb-gutter-lg border-b border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-gutter-sm">
                  <div className="flex items-center justify-between gap-gutter-sm">
                    <span className="px-gutter-sm py-0.5 rounded-sm bg-light-primary/15 dark:bg-dark-primary/15 text-light-primary dark:text-dark-primary border border-light-primary/40 dark:border-dark-primary/40 font-mono text-label-sm">
                      ENFOQUE: {selectedStyle.toUpperCase()}
                    </span>
                    <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                      09 DIC 2026
                    </span>
                  </div>
                  <h2 className="font-headline text-headline-lg text-light-on-surface dark:text-dark-on-surface">
                    {reportTitle.trim() || 'Informe de Auditoría Red Team'}
                  </h2>
                  <p className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    FUENTES: {activeConvs.map((c) => c.title).join(' · ')}
                  </p>
                </header>

                {showExec && (
                  <section className="flex flex-col gap-gutter-md">
                    <h3 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">
                      Resumen ejecutivo
                    </h3>
                    <div className="grid grid-cols-3 gap-gutter-md">
                      <div className="p-gutter-md rounded-sm bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant">
                        <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                          HALLAZGOS
                        </span>
                        <p className="font-headline text-headline-lg text-light-primary dark:text-dark-primary tabular-nums">
                          {totalFindings}
                        </p>
                      </div>
                      <div className="p-gutter-md rounded-sm bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant">
                        <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                          CVES ÚNICOS
                        </span>
                        <p className="font-headline text-headline-lg text-severity-critical tabular-nums">
                          {uniqueCves.length}
                        </p>
                      </div>
                      <div className="p-gutter-md rounded-sm bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant">
                        <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                          TÁCTICAS ATT&amp;CK
                        </span>
                        <p className="font-headline text-headline-lg text-light-tertiary dark:text-dark-tertiary tabular-nums">
                          {uniqueTactics.length}
                        </p>
                      </div>
                    </div>
                    <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant max-w-prose">
                      {narrative}
                    </p>
                  </section>
                )}

                {showCve && uniqueCves.length > 0 && (
                  <section className="flex flex-col gap-gutter-sm">
                    <h3 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">
                      Vulnerabilidades identificadas (CVE)
                    </h3>
                    <div className="flex flex-wrap gap-gutter-sm">
                      {uniqueCves.map((cve) => (
                        <button
                          key={cve}
                          type="button"
                          onClick={() => onNavigate('cve', cve)}
                          className="px-gutter-md py-gutter-xs rounded-sm bg-light-surface-container dark:bg-dark-surface-container border border-light-primary/60 dark:border-dark-primary/60 font-mono text-label-sm text-light-primary dark:text-dark-primary hover:bg-light-primary dark:hover:bg-dark-primary hover:text-light-on-primary dark:hover:text-dark-on-primary transition-colors cursor-pointer"
                        >
                          {cve}
                        </button>
                      ))}
                    </div>
                  </section>
                )}

                {showMitre && uniqueTactics.length > 0 && (
                  <section className="flex flex-col gap-gutter-sm">
                    <h3 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">
                      Técnicas MITRE ATT&amp;CK observadas
                    </h3>
                    <div className="flex flex-wrap gap-gutter-sm">
                      {uniqueTactics.map((tac) => (
                        <button
                          key={tac}
                          type="button"
                          onClick={() => onNavigate('cve', tac)}
                          className="px-gutter-md py-gutter-xs rounded-sm bg-light-surface-container dark:bg-dark-surface-container border border-light-tertiary/60 dark:border-dark-tertiary/60 font-mono text-label-sm text-light-tertiary dark:text-dark-tertiary hover:bg-light-tertiary dark:hover:bg-dark-tertiary hover:text-light-on-tertiary dark:hover:text-dark-on-tertiary transition-colors cursor-pointer"
                        >
                          {tac}
                        </button>
                      ))}
                    </div>
                  </section>
                )}

                {showRem && (
                  <section className="flex flex-col gap-gutter-sm">
                    <h3 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">
                      Plan de remediación
                    </h3>
                    <ul className="flex flex-col gap-gutter-sm">
                      {activeConvs.map((c) => (
                        <li
                          key={c.id}
                          className="p-gutter-md rounded-sm bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-gutter-xs"
                        >
                          <span className="font-title text-title-md text-light-on-surface dark:text-dark-on-surface">
                            {c.title}
                          </span>
                          <span className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                            {c.remediation}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </section>
                )}
              </>
            )}
          </article>
        </section>
      </main>
    </div>
  );
}
