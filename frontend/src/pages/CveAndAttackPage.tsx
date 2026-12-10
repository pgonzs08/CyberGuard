import { Search, MessagesSquare, Loader2, Sparkles, AlertCircle } from 'lucide-react';
import type { PageRoute } from '../assets/knowledgeData';
import { AppHeader } from '../components/AppHeader';
import { useCveAndAttackHook } from '../hooks/cveAndAttackHook';

interface CveAndAttackPageProps {
  initialItemId?: string | null;
  onNavigate: (route: PageRoute, itemId?: string, prefillChat?: string) => void;
  isDark: boolean;
  onToggleTheme: () => void;
}

export function CveAndAttackPage({
  initialItemId,
  onNavigate,
  isDark,
  onToggleTheme,
}: CveAndAttackPageProps) {
  const {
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
  } = useCveAndAttackHook(initialItemId);

  return (
    <div className="min-h-screen flex flex-col bg-light-surface dark:bg-dark-surface">
      <AppHeader
        activeRoute="cve"
        onNavigate={(route, itemId) => onNavigate(route, itemId)}
        isDark={isDark}
        onToggleTheme={onToggleTheme}
        rightSlot={
          <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
            CATÁLOGO: NVD + MITRE ATT&amp;CK v15
          </span>
        }
      />

      <main className="flex-1 max-w-7xl w-full mx-auto px-gutter-lg py-gutter-lg flex flex-col gap-gutter-lg">
        {/* Search Bar & Exploratory Filters */}
        <section className="p-gutter-lg rounded bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-gutter-md">
          <div className="flex flex-wrap items-end justify-between gap-gutter-md">
            <div className="flex flex-col gap-gutter-xs">
              <h1 className="font-headline text-headline-lg text-light-on-surface dark:text-dark-on-surface">
                Explorador CVE y MITRE ATT&amp;CK
              </h1>
              <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Consulta explicaciones detalladas mediante búsqueda exacta de objeto conocido o exploración por táctica, severidad y palabra clave.
              </p>
            </div>
            <span className="font-mono text-label-sm text-light-primary dark:text-dark-primary tabular-nums">
              {filteredItems.length} ELEMENTOS
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-12 gap-gutter-md items-end">
            {/* Known-item or keyword search */}
            <div className="md:col-span-6">
              <label className="flex flex-col gap-gutter-xs">
                <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Búsqueda exacta (CVE / ID) o explorativa
                </span>
                <div className="relative flex items-center gap-gutter-sm">
                  <div className="relative flex-1 flex items-center">
                    <span
                      aria-hidden="true"
                      className="absolute left-gutter-md text-light-on-surface-variant dark:text-dark-on-surface-variant pointer-events-none flex items-center"
                    >
                      <Search className="w-4 h-4" />
                    </span>
                    <input
                      type="search"
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' && searchQuery.trim() && filteredItems.length === 0) {
                          e.preventDefault();
                          void lookupThreatWithAi(searchQuery);
                        }
                      }}
                      placeholder="Ej. CVE-2024-21626, T1059.001, contenedor, PowerShell..."
                      className="w-full pl-10 pr-gutter-md py-gutter-sm rounded-sm bg-light-surface-container-lowest dark:bg-dark-surface-container-lowest text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant font-mono text-mono-md placeholder:text-light-outline dark:placeholder:text-dark-outline focus:border-light-primary dark:focus:border-dark-primary focus:ring-1 focus:ring-accent focus:outline-none"
                    />
                  </div>
                  {searchQuery.trim().length > 2 && (
                    <button
                      type="button"
                      onClick={() => void lookupThreatWithAi(searchQuery)}
                      disabled={isLookingUp}
                      title="Consultar identificador o término en base de inteligencia IA"
                      className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-sm rounded-sm bg-light-surface-container-high dark:bg-dark-surface-container-high border border-light-outline-variant dark:border-dark-outline-variant text-light-primary dark:text-dark-primary font-body text-label-lg hover:border-light-primary dark:hover:border-dark-primary transition-colors whitespace-nowrap shrink-0 cursor-pointer disabled:opacity-50"
                    >
                      {isLookingUp ? (
                        <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />
                      ) : (
                        <Sparkles className="w-4 h-4" aria-hidden="true" />
                      )}
                      <span>Consultar ID</span>
                    </button>
                  )}
                </div>
              </label>
            </div>

            {/* Type Filter */}
            <div className="md:col-span-3">
              <label className="flex flex-col gap-gutter-xs">
                <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Tipo de objeto
                </span>
                <select
                  value={filterType}
                  onChange={(e) => setFilterType(e.target.value as 'all' | 'cve' | 'attack')}
                  className="w-full px-gutter-md py-gutter-sm rounded-sm bg-light-surface-container-lowest dark:bg-dark-surface-container-lowest text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant font-body text-body-md focus:border-light-primary dark:focus:border-dark-primary focus:outline-none"
                >
                  <option value="all">Todos (CVE + ATT&amp;CK)</option>
                  <option value="cve">Solo CVE</option>
                  <option value="attack">Solo MITRE ATT&amp;CK</option>
                </select>
              </label>
            </div>

            {/* Tactic / Severity Filter */}
            <div className="md:col-span-3">
              <label className="flex flex-col gap-gutter-xs">
                <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Severidad / Táctica
                </span>
                <select
                  value={filterTag}
                  onChange={(e) => setFilterTag(e.target.value)}
                  className="w-full px-gutter-md py-gutter-sm rounded-sm bg-light-surface-container-lowest dark:bg-dark-surface-container-lowest text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant font-body text-body-md focus:border-light-primary dark:focus:border-dark-primary focus:outline-none"
                >
                  <option value="all">Todas las categorías</option>
                  <option value="CRÍTICA">Severidad Crítica</option>
                  <option value="ALTA">Severidad Alta</option>
                  <option value="Execution">Táctica: Execution</option>
                  <option value="Initial Access">Táctica: Initial Access</option>
                  <option value="Privilege Escalation">Táctica: Privilege Escalation</option>
                </select>
              </label>
            </div>
          </div>

          {lookupError && (
            <div
              role="alert"
              className="p-gutter-sm rounded-sm bg-light-error-container dark:bg-dark-error-container text-light-on-error-container dark:text-dark-on-error-container flex items-center gap-gutter-sm font-body text-body-md"
            >
              <AlertCircle className="w-4 h-4 shrink-0" aria-hidden="true" />
              <span>{lookupError}</span>
            </div>
          )}
        </section>

        {/* Master-Detail Split Grid */}
        <section className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start">
          {/* Left: Catalog Results */}
          <div className="lg:col-span-5 flex flex-col gap-gutter-sm">
            {filteredItems.length === 0 ? (
              <div className="p-gutter-lg rounded bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-gutter-md">
                <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  No se encontraron CVEs ni técnicas MITRE ATT&amp;CK con ese criterio en el catálogo local.
                </p>
                {searchQuery.trim() && (
                  <button
                    type="button"
                    onClick={() => void lookupThreatWithAi(searchQuery)}
                    disabled={isLookingUp}
                    className="self-start inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-sm bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary font-body text-label-lg cursor-pointer"
                  >
                    {isLookingUp ? (
                      <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />
                    ) : (
                      <Sparkles className="w-4 h-4" aria-hidden="true" />
                    )}
                    <span>Analizar &quot;{searchQuery.trim()}&quot; con IA</span>
                  </button>
                )}
              </div>
            ) : (
              filteredItems.map((item) => {
                const isSelected = item.id === selectedId;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setSelectedId(item.id)}
                    className={`w-full text-left p-gutter-md rounded border flex flex-col gap-gutter-xs transition-colors cursor-pointer ${
                      isSelected
                        ? 'bg-light-surface-container-high dark:bg-dark-surface-container-high border-light-primary dark:border-dark-primary'
                        : 'bg-light-surface-container dark:bg-dark-surface-container border-light-outline-variant dark:border-dark-outline-variant hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high'
                    }`}
                  >
                    <div className="w-full flex items-center justify-between gap-gutter-sm">
                      <span
                        className={`font-mono text-label-sm ${
                          item.kind === 'cve'
                            ? 'text-light-primary dark:text-dark-primary'
                            : 'text-light-tertiary dark:text-dark-tertiary'
                        }`}
                      >
                        {item.id}
                      </span>
                      <span
                        className={`px-gutter-sm py-0.5 rounded-sm font-mono text-label-sm tabular-nums ${
                          item.tag === 'CRÍTICA'
                            ? 'bg-light-error-container dark:bg-dark-error-container text-light-on-error-container dark:text-dark-on-error-container'
                            : 'bg-light-surface-container-highest dark:bg-dark-surface-container-highest text-light-on-surface-variant dark:text-dark-on-surface-variant'
                        }`}
                      >
                        {item.score}
                      </span>
                    </div>
                    <h2 className="font-title text-title-md text-light-on-surface dark:text-dark-on-surface">
                      {item.title}
                    </h2>
                    <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                      {item.tag}
                    </span>
                  </button>
                );
              })
            )}
          </div>

          {/* Right: Detailed Explanation Panel */}
          {selectedItem && (
            <article className="lg:col-span-7 p-gutter-xl rounded bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-gutter-lg">
              {isLookingUp ? (
                <div className="py-section flex items-center justify-center gap-gutter-sm text-light-primary dark:text-dark-primary">
                  <Loader2 className="w-5 h-5 animate-spin" aria-hidden="true" />
                  <span className="font-mono text-label-sm">GENERANDO FICHA TÉCNICA...</span>
                </div>
              ) : (
                <>
                  <header className="flex flex-wrap items-start justify-between gap-gutter-md pb-gutter-md border-b border-light-outline-variant dark:border-dark-outline-variant">
                    <div className="flex flex-col gap-gutter-xs">
                      <div className="flex items-center gap-gutter-sm">
                        <span
                          className={`px-gutter-sm py-0.5 rounded-sm font-mono text-label-sm border ${
                            selectedItem.kind === 'cve'
                              ? 'bg-light-primary/15 dark:bg-dark-primary/15 text-light-primary dark:text-dark-primary border-light-primary/40 dark:border-dark-primary/40'
                              : 'bg-light-tertiary/15 dark:bg-dark-tertiary/15 text-light-tertiary dark:text-dark-tertiary border-light-tertiary/40 dark:border-dark-tertiary/40'
                          }`}
                        >
                          {selectedItem.id}
                        </span>
                        <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                          {selectedItem.tag}
                        </span>
                      </div>
                      <h2 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface mt-gutter-xs">
                        {selectedItem.title}
                      </h2>
                    </div>

                    <div className="px-gutter-md py-gutter-xs rounded-sm bg-light-surface-container-lowest dark:bg-dark-surface-container-lowest border border-light-outline-variant dark:border-dark-outline-variant font-mono text-label-sm text-light-primary dark:text-dark-primary tabular-nums">
                      {selectedItem.score}
                    </div>
                  </header>

                  <div className="p-gutter-md rounded-sm bg-light-surface-container-lowest dark:bg-dark-surface-container-lowest border border-light-outline-variant dark:border-dark-outline-variant font-mono text-mono-md text-light-on-surface-variant dark:text-dark-on-surface-variant break-all">
                    {selectedItem.vector}
                  </div>

                  <div className="flex flex-col gap-gutter-sm">
                    <h3 className="font-title text-title-lg text-light-on-surface dark:text-dark-on-surface">
                      Explicación técnica
                    </h3>
                    <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant max-w-prose">
                      {selectedItem.summary}
                    </p>
                  </div>

                  <div className="flex flex-col gap-gutter-sm">
                    <h3 className="font-title text-title-lg text-light-on-surface dark:text-dark-on-surface">
                      Mecanismo de explotación
                    </h3>
                    <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant max-w-prose">
                      {selectedItem.mechanism}
                    </p>
                  </div>

                  <div className="flex flex-col gap-gutter-sm">
                    <h3 className="font-title text-title-lg text-light-on-surface dark:text-dark-on-surface">
                      Detección y mitigación
                    </h3>
                    <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant max-w-prose">
                      {selectedItem.mitigation}
                    </p>
                  </div>

                  <footer className="pt-gutter-md border-t border-light-outline-variant dark:border-dark-outline-variant flex flex-wrap items-center justify-between gap-gutter-md">
                    <div className="flex flex-wrap items-center gap-gutter-xs">
                      <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant mr-gutter-xs">
                        RELACIONADOS:
                      </span>
                      {selectedItem.related.map((rel) => (
                        <button
                          key={rel}
                          type="button"
                          onClick={() => selectOrLookupItem(rel)}
                          className="px-gutter-sm py-0.5 rounded-sm bg-light-surface-container-high dark:bg-dark-surface-container-high border border-light-outline-variant dark:border-dark-outline-variant font-mono text-label-sm text-light-primary dark:text-dark-primary hover:border-light-primary dark:hover:border-dark-primary cursor-pointer"
                        >
                          {rel}
                        </button>
                      ))}
                    </div>

                    <button
                      type="button"
                      onClick={() =>
                        onNavigate(
                          'chat',
                          undefined,
                          `Analiza el impacto, detección y mitigación de **${selectedItem.id}** (${selectedItem.title}) en nuestro entorno de auditoría.`
                        )
                      }
                      className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-sm bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary font-body text-label-lg hover:bg-light-primary-container dark:hover:bg-dark-primary-container whitespace-nowrap shrink-0 cursor-pointer"
                    >
                      <MessagesSquare className="w-4 h-4" aria-hidden="true" />
                      <span>Consultar en Chat</span>
                    </button>
                  </footer>
                </>
              )}
            </article>
          )}
        </section>
      </main>
    </div>
  );
}
