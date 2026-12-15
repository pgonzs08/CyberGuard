import { useMemo, useState } from 'react';
import { 
  INITIAL_REPORT_INFO_OPTIONS
} from '../assets/knowledgeData';
import type {
  Conversation,
  ReportInfoOption,
  ReportStyle,
} from '../assets/knowledgeData';

export interface DerivedConversationSource {
  id: string;
  title: string;
  date: string;
  findings: number;
  cves: string[];
  tactics: string[];
  summary: string;
  remediation: string;
}

const DEFAULT_SUMMARIES: Record<string, { date: string; summary: string; remediation: string }> = {
  'conv-1': {
    date: '09 Dic 2026',
    summary:
      'Exposición crítica en balanceador NetScaler ADC permitiendo extracción de tokens de sesión y escape potencial en nodos worker runc 1.1.11.',
    remediation: 'Actualizar NetScaler ADC y runc >= 1.1.12; invalidar sesiones activas.',
  },
  'conv-2': {
    date: '08 Dic 2026',
    summary:
      'ServiceAccount con permisos cluster-admin montado por defecto en pods de ingesta, habilitando movimiento lateral hacia el plano de control.',
    remediation:
      'Desactivar automountServiceAccountToken y aplicar políticas RBAC de mínimo privilegio.',
  },
  'conv-3': {
    date: '06 Dic 2026',
    summary:
      'Validación de telemetría EDR frente a ejecución de scripts PowerShell ofuscados en estaciones corporativas.',
    remediation: 'Activar Script Block Logging (ID 4104) y Constrained Language Mode.',
  },
};

export function useReportGeneratorHook(conversations: Conversation[]) {
  const conversationSources: DerivedConversationSource[] = useMemo(() => {
    return conversations.map((conv) => {
      const fullText = conv.messages.map((m) => m.text).join('\n');
      const cves = [...new Set(fullText.match(/CVE-\d{4}-\d{4,7}/g) ?? [])];
      const tactics = [...new Set(fullText.match(/\bT\d{4}(?:\.\d{3})?\b/g) ?? [])];
      const preset = DEFAULT_SUMMARIES[conv.id];
      const lastAgentMsg = [...conv.messages].reverse().find((m) => m.role === 'agent');
      const fallbackSummary = lastAgentMsg
        ? lastAgentMsg.text.replace(/[#*`]/g, '').slice(0, 180).trim() + '...'
        : 'Sesión de auditoría multiagente registrada.';

      return {
        id: conv.id,
        title: conv.title,
        date: preset?.date ?? conv.updated,
        findings: Math.max(cves.length + tactics.length > 0 ? cves.length + tactics.length - 1 : 1, 1),
        cves,
        tactics,
        summary: preset?.summary ?? fallbackSummary,
        remediation:
          preset?.remediation ??
          'Aplicar parches priorizados según severidad CVSS y reforzar controles de detección para las técnicas observadas.',
      };
    });
  }, [conversations]);

  const [selectedConvIds, setSelectedConvIds] = useState<Set<string>>(
    () => new Set(conversations.slice(0, 2).map((c) => c.id))
  );
  const [reportTitle, setReportTitle] = useState('Informe de Auditoría Red Team — Q4 2026');
  const [selectedStyle, setSelectedStyle] = useState<ReportStyle>('Técnico');
  const [infoOptions, setInfoOptions] = useState<ReportInfoOption[]>(INITIAL_REPORT_INFO_OPTIONS);
  const [copied, setCopied] = useState(false);
  const [aiNarrative, setAiNarrative] = useState<string | null>(null);
  const [isSynthesizing, setIsSynthesizing] = useState(false);
  const [synthesisError, setSynthesisError] = useState<string | null>(null);

  const toggleConversation = (id: string) => {
    setAiNarrative(null);
    setSelectedConvIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const toggleInfoOption = (id: ReportInfoOption['id']) => {
    setInfoOptions((prev) =>
      prev.map((opt) => (opt.id === id ? { ...opt, checked: !opt.checked } : opt))
    );
  };

  const activeConvs = useMemo(
    () => conversationSources.filter((c) => selectedConvIds.has(c.id)),
    [conversationSources, selectedConvIds]
  );

  const totalFindings = useMemo(
    () => activeConvs.reduce((acc, c) => acc + c.findings, 0),
    [activeConvs]
  );

  const uniqueCves = useMemo(
    () => [...new Set(activeConvs.flatMap((c) => c.cves))],
    [activeConvs]
  );

  const uniqueTactics = useMemo(
    () => [...new Set(activeConvs.flatMap((c) => c.tactics))],
    [activeConvs]
  );

  const defaultNarrative = useMemo(() => {
    if (selectedStyle === 'Ejecutivo') {
      return 'La auditoría identificó vectores críticos que comprometen el perímetro y la segmentación interna de contenedores. Se recomienda remediación inmediata en las próximas 72 horas.';
    }
    if (selectedStyle === 'Cumplimiento') {
      return 'Los hallazgos impactan directamente los controles de gestión de vulnerabilidades y control de acceso privilegiado (ISO 27001 A.8.8 / NIST PR.AC).';
    }
    return 'Durante las sesiones multiagente seleccionadas se validaron cadenas de explotación completas desde exposición perimetral hasta escalada en clúster.';
  }, [selectedStyle]);

  const showExec = infoOptions.find((o) => o.id === 'execSummary')?.checked ?? true;
  const showCve = infoOptions.find((o) => o.id === 'cveTable')?.checked ?? true;
  const showMitre = infoOptions.find((o) => o.id === 'mitreMatrix')?.checked ?? true;
  const showRem = infoOptions.find((o) => o.id === 'remediation')?.checked ?? true;

  const buildMarkdown = () => {
    const titleText = reportTitle.trim() || 'Informe de Auditoría Red Team';
    const lines: string[] = [
      `# ${titleText}`,
      '',
      `- **Enfoque:** ${selectedStyle.toUpperCase()}`,
      `- **Fecha:** 09 DIC 2026`,
      `- **Fuentes:** ${activeConvs.map((c) => c.title).join(' · ')}`,
      '',
    ];

    if (showExec) {
      lines.push(
        '## Resumen ejecutivo',
        '',
        `- **Hallazgos:** ${totalFindings}`,
        `- **CVEs únicos:** ${uniqueCves.length}`,
        `- **Tácticas ATT&CK:** ${uniqueTactics.length}`,
        '',
        aiNarrative || defaultNarrative,
        ''
      );
    }

    if (showCve && uniqueCves.length > 0) {
      lines.push('## Vulnerabilidades identificadas (CVE)', '');
      uniqueCves.forEach((cve) => lines.push(`- ${cve}`));
      lines.push('');
    }

    if (showMitre && uniqueTactics.length > 0) {
      lines.push('## Técnicas MITRE ATT&CK observadas', '');
      uniqueTactics.forEach((tac) => lines.push(`- ${tac}`));
      lines.push('');
    }

    if (showRem) {
      lines.push('## Plan de remediación', '');
      activeConvs.forEach((c) => {
        lines.push(`### ${c.title}`, '', c.remediation, '');
      });
    }

    return lines.join('\n');
  };

  const copyMarkdown = async () => {
    const md = buildMarkdown();
    try {
      await navigator.clipboard.writeText(md);
    } catch {
      // Fallback if clipboard API is restricted
    }
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  const synthesizeWithAi = async () => {
    if (activeConvs.length === 0 || isSynthesizing) return;
    setIsSynthesizing(true);
    setSynthesisError(null);
    try {
      const res = await fetch('/api/report-compile', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          title: reportTitle,
          style: selectedStyle,
          conversations: activeConvs,
        }),
      });
      const data = (await res.json()) as { executiveNarrative?: string; error?: string };
      if (!res.ok) {
        throw new Error(data.error || 'No se pudo sintetizar el resumen con IA.');
      }
      if (data.executiveNarrative) {
        setAiNarrative(data.executiveNarrative);
      }
    } catch (err: unknown) {
      setSynthesisError(err instanceof Error ? err.message : 'Error al compilar síntesis.');
    } finally {
      setIsSynthesizing(false);
    }
  };

  return {
    conversationSources,
    selectedConvIds,
    toggleConversation,
    reportTitle,
    setReportTitle,
    selectedStyle,
    setSelectedStyle: (style: ReportStyle) => {
      setSelectedStyle(style);
      setAiNarrative(null);
    },
    infoOptions,
    toggleInfoOption,
    activeConvs,
    totalFindings,
    uniqueCves,
    uniqueTactics,
    narrative: aiNarrative || defaultNarrative,
    showExec,
    showCve,
    showMitre,
    showRem,
    copied,
    copyMarkdown,
    isSynthesizing,
    synthesisError,
    synthesizeWithAi,
  };
}
