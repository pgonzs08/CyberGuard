import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, within } from '@testing-library/react';
import { CveAndAttackPage } from '../../src/pages/CveAndAttackPage';

describe('CveAndAttackPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('renders catalog items, filters by query and type, and updates detail panel', () => {
    render(
      <CveAndAttackPage onNavigate={vi.fn()} isDark={true} onToggleTheme={vi.fn()} />
    );

    expect(screen.getByText('6 ELEMENTOS')).toBeInTheDocument();
    const detailPanel = screen.getByRole('article');
    expect(
      within(detailPanel).getByRole('heading', {
        level: 2,
        name: 'Fuga de descriptor de archivo en runc (Container Escape)',
      })
    ).toBeInTheDocument();

    const searchInput = screen.getByPlaceholderText(/Ej\. CVE-2024-21626/i);
    fireEvent.change(searchInput, { target: { value: 'Citrix' } });

    expect(screen.getByText('1 ELEMENTOS')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Citrix Bleed/i }));
    expect(within(detailPanel).getByText(/CVSS:3\.1\/AV:N/i)).toBeInTheDocument();

    // Clear search and filter only MITRE ATT&CK + Execution
    fireEvent.change(searchInput, { target: { value: '' } });
    fireEvent.change(screen.getByLabelText(/Tipo de objeto/i), {
      target: { value: 'attack' },
    });
    fireEvent.change(screen.getByLabelText(/Severidad \/ Táctica/i), {
      target: { value: 'Execution' },
    });

    expect(screen.getByText('1 ELEMENTOS')).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: /Command and Scripting Interpreter: PowerShell/i })
    ).toBeInTheDocument();
  });

  it('jumps to related technique and navigates to chat with prefill prompt', () => {
    const onNavigate = vi.fn();
    render(
      <CveAndAttackPage onNavigate={onNavigate} isDark={true} onToggleTheme={vi.fn()} />
    );

    fireEvent.click(screen.getByRole('button', { name: 'T1059.001' }));

    const detailPanel = screen.getByRole('article');
    expect(
      within(detailPanel).getByRole('heading', {
        level: 2,
        name: 'Command and Scripting Interpreter: PowerShell',
      })
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Consultar en Chat' }));
    expect(onNavigate).toHaveBeenCalledWith(
      'chat',
      undefined,
      expect.stringContaining('T1059.001')
    );
  });

  it('queries /api/cve-lookup when searching an unknown CVE identifier', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({
          id: 'CVE-2025-9999',
          kind: 'cve',
          title: 'Vulnerabilidad simulada de prueba',
          tag: 'ALTA',
          score: 'CVSS 7.8',
          vector: 'CVSS:3.1/AV:N/AC:L/PR:L/UI:N/S:U/C:H/I:H/A:N',
          summary: 'Resumen técnico generado por IA.',
          mechanism: 'Mecanismo de prueba.',
          mitigation: 'Mitigación de prueba.',
          related: ['T1190'],
        }),
      })
    );

    render(
      <CveAndAttackPage onNavigate={vi.fn()} isDark={true} onToggleTheme={vi.fn()} />
    );

    const searchInput = screen.getByPlaceholderText(/Ej\. CVE-2024-21626/i);
    fireEvent.change(searchInput, { target: { value: 'CVE-2025-9999' } });

    expect(screen.getByText('0 ELEMENTOS')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Analizar "CVE-2025-9999" con IA/i }));

    const detailPanel = screen.getByRole('article');
    expect(
      await within(detailPanel).findByRole('heading', {
        level: 2,
        name: 'Vulnerabilidad simulada de prueba',
      })
    ).toBeInTheDocument();
    expect(screen.getByText('1 ELEMENTOS')).toBeInTheDocument();
  });
});
