import { ShieldAlert, Crosshair, MessagesSquare, Radar, FileText, ArrowUpRight, Sun, Moon } from 'lucide-react';
import { motion } from 'motion/react';
import type { PageRoute } from '../assets/knowledgeData';
import { TopologyCanvas } from '../components/TopologyCanvas';
import { useHeroHook } from '../hooks/heroHook';

interface HeroPageProps {
  onNavigate: (route: PageRoute) => void;
  isDark: boolean;
  onToggleTheme: () => void;
}

export function HeroPage({ onNavigate, isDark, onToggleTheme }: HeroPageProps) {
  const { coordsText, handleCoordsChange } = useHeroHook();

  return (
    <div className="relative min-h-screen flex flex-col justify-between overflow-hidden bg-light-surface dark:bg-dark-surface">
      <TopologyCanvas onCoordsChange={handleCoordsChange} />

      <div
        className={`absolute inset-0 pointer-events-none ${
          isDark
            ? 'bg-gradient-to-b from-dark-surface/85 via-dark-surface/35 to-dark-surface/95'
            : 'bg-gradient-to-b from-light-surface/85 via-light-surface/45 to-light-surface/95'
        }`}
      />

      {/* Minimal Top Telemetry Bar */}
      <header className="relative z-10 w-full max-w-7xl mx-auto px-gutter-lg py-gutter-lg flex items-center justify-between gap-gutter-md border-b border-light-outline-variant/40 dark:border-dark-outline-variant/40">
        <div className="flex items-center gap-gutter-sm">
          <div className="w-9 h-9 rounded-sm bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary flex items-center justify-center shrink-0">
            <ShieldAlert className="w-5 h-5" aria-hidden="true" />
          </div>
          <div className="flex flex-col">
            <span className="font-headline text-title-lg text-light-on-surface dark:text-dark-on-surface leading-none">
              CyberGuard
            </span>
            <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              RED TEAM OPS
            </span>
          </div>
        </div>

        <div className="flex items-center gap-gutter-sm">
          <div className="hidden sm:flex items-center gap-gutter-sm px-gutter-md py-gutter-xs rounded-sm bg-light-surface-container/90 dark:bg-dark-surface-container/90 border border-light-outline-variant dark:border-dark-outline-variant">
            <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
              {coordsText}
            </span>
          </div>
          <button
            type="button"
            onClick={onToggleTheme}
            aria-label={isDark ? 'Cambiar a modo claro' : 'Cambiar a modo oscuro'}
            className="inline-flex items-center justify-center w-9 h-9 rounded-sm bg-light-surface-container/90 dark:bg-dark-surface-container/90 text-light-on-surface-variant dark:text-dark-on-surface-variant border border-light-outline-variant dark:border-dark-outline-variant hover:text-light-primary dark:hover:text-dark-primary transition-colors cursor-pointer"
          >
            {isDark ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
          </button>
        </div>
      </header>

      {/* Center Hero Statement */}
      <main className="relative z-10 w-full max-w-7xl mx-auto px-gutter-lg py-section flex flex-col gap-gutter-xl my-auto">
        <motion.div
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.28, ease: [0.16, 1, 0.3, 1] }}
          className="max-w-3xl flex flex-col gap-gutter-md"
        >
          <div className="inline-flex items-center gap-gutter-sm self-start px-gutter-sm py-gutter-xs rounded-sm bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant">
            <Crosshair className="w-3.5 h-3.5 text-light-primary dark:text-dark-primary" aria-hidden="true" />
            <span className="font-mono text-label-sm text-light-primary dark:text-dark-primary">
              PLATAFORMA DE AUDITORÍA OFENSIVA
            </span>
          </div>

          <h1 className="font-display text-display-lg-mobile md:text-display-lg text-light-on-surface dark:text-dark-on-surface text-balance">
            Orquesta auditorías Red Team con inteligencia multiagente.
          </h1>

          <p className="font-body text-body-lg text-light-on-surface-variant dark:text-dark-on-surface-variant max-w-prose text-pretty">
            Ejecuta reconocimiento y análisis de vectores en tiempo real, cruza hallazgos con CVEs y técnicas MITRE ATT&amp;CK, y compila informes ejecutivos listos para entrega.
          </p>
        </motion.div>

        {/* Three Portal Destinations */}
        <section
          aria-label="Módulos principales de CyberGuard"
          className="grid grid-cols-1 md:grid-cols-3 gap-gutter-lg items-stretch"
        >
          {/* Portal 1: Cyberguard Chat */}
          <button
            type="button"
            onClick={() => onNavigate('chat')}
            className="text-left group h-full p-gutter-lg rounded bg-light-surface-container/95 dark:bg-dark-surface-container/95 border border-light-outline-variant dark:border-dark-outline-variant flex flex-col justify-between gap-gutter-lg transition-all duration-state-change ease-state-change hover:-translate-y-1 hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high hover:border-light-primary dark:hover:border-dark-primary focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent cursor-pointer"
          >
            <div className="flex flex-col gap-gutter-sm">
              <header className="flex items-center justify-between gap-gutter-sm">
                <div className="w-10 h-10 rounded-sm bg-light-surface-container-highest dark:bg-dark-surface-container-highest border border-light-outline-variant dark:border-dark-outline-variant flex items-center justify-center text-light-primary dark:text-dark-primary">
                  <MessagesSquare className="w-5 h-5" aria-hidden="true" />
                </div>
                <span className="font-mono text-label-sm text-light-primary dark:text-dark-primary">
                  01 · MULTIAGENTE
                </span>
              </header>
              <h2 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface mt-gutter-xs">
                Cyberguard Chat
              </h2>
              <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Conversaciones en Markdown con agentes especializados, edición de prompts enviados y enlaces directos a cada CVE o técnica citada.
              </p>
            </div>
            <footer className="w-full flex items-center justify-between pt-gutter-sm border-t border-light-outline-variant dark:border-dark-outline-variant">
              <span className="font-body text-label-lg text-light-on-surface dark:text-dark-on-surface group-hover:text-light-primary dark:group-hover:text-dark-primary transition-colors">
                Abrir consola de chat
              </span>
              <ArrowUpRight className="w-4 h-4 text-light-primary dark:text-dark-primary transition-transform duration-state-change group-hover:translate-x-0.5 group-hover:-translate-y-0.5" />
            </footer>
          </button>

          {/* Portal 2: CVE and ATT&CK */}
          <button
            type="button"
            onClick={() => onNavigate('cve')}
            className="text-left group h-full p-gutter-lg rounded bg-light-surface-container/95 dark:bg-dark-surface-container/95 border border-light-outline-variant dark:border-dark-outline-variant flex flex-col justify-between gap-gutter-lg transition-all duration-state-change ease-state-change hover:-translate-y-1 hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high hover:border-light-tertiary dark:hover:border-dark-tertiary focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent cursor-pointer"
          >
            <div className="flex flex-col gap-gutter-sm">
              <header className="flex items-center justify-between gap-gutter-sm">
                <div className="w-10 h-10 rounded-sm bg-light-surface-container-highest dark:bg-dark-surface-container-highest border border-light-outline-variant dark:border-dark-outline-variant flex items-center justify-center text-light-tertiary dark:text-dark-tertiary">
                  <Radar className="w-5 h-5" aria-hidden="true" />
                </div>
                <span className="font-mono text-label-sm text-light-tertiary dark:text-dark-tertiary">
                  02 · INTELIGENCIA
                </span>
              </header>
              <h2 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface mt-gutter-xs">
                CVE and ATT&amp;CK
              </h2>
              <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Búsqueda exacta de vulnerabilidades conocidas y exploración táctica de técnicas MITRE ATT&amp;CK con explicaciones y mitigación.
              </p>
            </div>
            <footer className="w-full flex items-center justify-between pt-gutter-sm border-t border-light-outline-variant dark:border-dark-outline-variant">
              <span className="font-body text-label-lg text-light-on-surface dark:text-dark-on-surface group-hover:text-light-tertiary dark:group-hover:text-dark-tertiary transition-colors">
                Explorar base de amenazas
              </span>
              <ArrowUpRight className="w-4 h-4 text-light-tertiary dark:text-dark-tertiary transition-transform duration-state-change group-hover:translate-x-0.5 group-hover:-translate-y-0.5" />
            </footer>
          </button>

          {/* Portal 3: Report Generator */}
          <button
            type="button"
            onClick={() => onNavigate('report')}
            className="text-left group h-full p-gutter-lg rounded bg-light-surface-container/95 dark:bg-dark-surface-container/95 border border-light-outline-variant dark:border-dark-outline-variant flex flex-col justify-between gap-gutter-lg transition-all duration-state-change ease-state-change hover:-translate-y-1 hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high hover:border-light-primary dark:hover:border-dark-primary focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent cursor-pointer"
          >
            <div className="flex flex-col gap-gutter-sm">
              <header className="flex items-center justify-between gap-gutter-sm">
                <div className="w-10 h-10 rounded-sm bg-light-surface-container-highest dark:bg-dark-surface-container-highest border border-light-outline-variant dark:border-dark-outline-variant flex items-center justify-center text-light-primary dark:text-dark-primary">
                  <FileText className="w-5 h-5" aria-hidden="true" />
                </div>
                <span className="font-mono text-label-sm text-light-primary dark:text-dark-primary">
                  03 · ENTREGABLES
                </span>
              </header>
              <h2 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface mt-gutter-xs">
                Report Generator
              </h2>
              <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Selecciona múltiples sesiones de auditoría, personaliza estilo y bloques de información, y previsualiza el informe final al instante.
              </p>
            </div>
            <footer className="w-full flex items-center justify-between pt-gutter-sm border-t border-light-outline-variant dark:border-dark-outline-variant">
              <span className="font-body text-label-lg text-light-on-surface dark:text-dark-on-surface group-hover:text-light-primary dark:group-hover:text-dark-primary transition-colors">
                Compilar informe
              </span>
              <ArrowUpRight className="w-4 h-4 text-light-primary dark:text-dark-primary transition-transform duration-state-change group-hover:translate-x-0.5 group-hover:-translate-y-0.5" />
            </footer>
          </button>
        </section>
      </main>

      {/* Minimal Footer */}
      <footer className="relative z-10 w-full max-w-7xl mx-auto px-gutter-lg py-gutter-md flex flex-wrap items-center justify-between gap-gutter-md border-t border-light-outline-variant/40 dark:border-dark-outline-variant/40">
        <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
          MUEVE EL CURSOR SOBRE LA MALLA PARA TRAZAR VECTORES DE ATAQUE
        </span>
        <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
          CYBERGUARD · OPERACIONES RED TEAM
        </span>
      </footer>
    </div>
  );
}
