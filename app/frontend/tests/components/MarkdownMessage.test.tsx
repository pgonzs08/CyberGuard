import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { MarkdownMessage } from '../../src/components/MarkdownMessage';

describe('MarkdownMessage', () => {
  it('renders headings, lists, inline code, and fenced code blocks', () => {
    const md = [
      '### Hallazgos iniciales',
      '',
      'Se revisó el servicio `runc`:',
      '- Elemento **crítico** detectado',
      '',
      '```bash',
      'curl -sk https://api.internal/health',
      '```',
    ].join('\n');

    render(<MarkdownMessage content={md} />);

    expect(screen.getByRole('heading', { level: 3, name: 'Hallazgos iniciales' })).toBeInTheDocument();
    expect(screen.getByText('runc')).toBeInTheDocument();
    expect(screen.getByText('crítico')).toBeInTheDocument();
    expect(screen.getByText('curl -sk https://api.internal/health')).toBeInTheDocument();
  });

  it('turns CVE and MITRE ATT&CK identifiers into interactive citation buttons', () => {
    const onCitationClick = vi.fn();
    const md =
      'Se detectó **CVE-2024-21626** junto con ejecución **T1059.001** y acceso inicial T1190.';

    render(<MarkdownMessage content={md} onCitationClick={onCitationClick} />);

    const cveBtn = screen.getByRole('button', { name: /CVE-2024-21626/i });
    const subTechBtn = screen.getByRole('button', { name: /T1059\.001/i });
    const techBtn = screen.getByRole('button', { name: /T1190/i });

    fireEvent.click(cveBtn);
    fireEvent.click(subTechBtn);
    fireEvent.click(techBtn);

    expect(onCitationClick).toHaveBeenNthCalledWith(1, 'CVE-2024-21626');
    expect(onCitationClick).toHaveBeenNthCalledWith(2, 'T1059.001');
    expect(onCitationClick).toHaveBeenNthCalledWith(3, 'T1190');
  });
});
