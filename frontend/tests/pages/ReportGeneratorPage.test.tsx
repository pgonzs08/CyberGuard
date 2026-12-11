import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { ReportGeneratorPage } from '../../src/pages/ReportGeneratorPage';
import { INITIAL_CONVERSATIONS } from '../../src/assets/knowledgeData';

describe('ReportGeneratorPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: {
        writeText: vi.fn().mockResolvedValue(undefined),
      },
    });
  });

  it('computes live preview metrics and updates when toggling source conversations and sections', () => {
    const onNavigate = vi.fn();

    render(
      <ReportGeneratorPage
        conversations={INITIAL_CONVERSATIONS}
        onNavigate={onNavigate}
        isDark={true}
        onToggleTheme={vi.fn()}
      />
    );

    expect(screen.getByText('2 SESIONES SELECCIONADAS')).toBeInTheDocument();
    expect(screen.getByText(/FUENTES: Auditoría Perimetral Q4 · Escalada en Cluster K8s/i)).toBeInTheDocument();

    // Uncheck second conversation
    const k8sCheckbox = screen.getByRole('checkbox', { name: /Escalada en Cluster K8s/i });
    fireEvent.click(k8sCheckbox);

    expect(screen.getByText('1 SESIONES SELECCIONADAS')).toBeInTheDocument();
    expect(screen.getByText(/FUENTES: Auditoría Perimetral Q4$/i)).toBeInTheDocument();

    // Toggle remediation section off
    const remediationToggle = screen.getByRole('checkbox', {
      name: /Plan de remediación priorizado/i,
    });
    fireEvent.click(remediationToggle);
    expect(screen.queryByRole('heading', { level: 3, name: 'Plan de remediación' })).not.toBeInTheDocument();

    // Clicking CVE tag navigates to cve explorer
    fireEvent.click(screen.getByRole('button', { name: 'CVE-2023-4966' }));
    expect(onNavigate).toHaveBeenCalledWith('cve', 'CVE-2023-4966');
  });

  it('switches report template tone, updates title, and copies Markdown to clipboard', async () => {
    render(
      <ReportGeneratorPage
        conversations={INITIAL_CONVERSATIONS}
        onNavigate={vi.fn()}
        isDark={true}
        onToggleTheme={vi.fn()}
      />
    );

    const titleInput = screen.getByLabelText(/Título del documento/i);
    fireEvent.change(titleInput, { target: { value: 'Informe Ejecutivo Q1' } });
    expect(screen.getByRole('heading', { level: 2, name: 'Informe Ejecutivo Q1' })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Ejecutivo' }));
    expect(screen.getByText('ENFOQUE: EJECUTIVO')).toBeInTheDocument();
    expect(screen.getByText(/remediación inmediata en las próximas 72 horas/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Copiar Markdown' }));

    await waitFor(() => {
      expect(navigator.clipboard.writeText).toHaveBeenCalledWith(
        expect.stringContaining('# Informe Ejecutivo Q1')
      );
    });
    expect(screen.getByRole('button', { name: '¡Copiado!' })).toBeInTheDocument();
  });

  it('calls /api/report-compile when clicking Sintetizar con IA', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({
          executiveNarrative: 'Síntesis estratégica compilada automáticamente.',
        }),
      })
    );

    render(
      <ReportGeneratorPage
        conversations={INITIAL_CONVERSATIONS}
        onNavigate={vi.fn()}
        isDark={true}
        onToggleTheme={vi.fn()}
      />
    );

    fireEvent.click(screen.getByRole('button', { name: 'Sintetizar con IA' }));

    expect(
      await screen.findByText('Síntesis estratégica compilada automáticamente.')
    ).toBeInTheDocument();
  });
});
