import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { HeroPage } from '../../src/pages/HeroPage';

describe('HeroPage', () => {
  it('renders hero headline, telemetry status, and three operational portal cards', () => {
    const onNavigate = vi.fn();
    const onToggleTheme = vi.fn();

    render(<HeroPage onNavigate={onNavigate} isDark={true} onToggleTheme={onToggleTheme} />);

    expect(
      screen.getByRole('heading', {
        level: 1,
        name: /Orquesta auditorías Red Team con inteligencia multiagente/i,
      })
    ).toBeInTheDocument();
    expect(screen.getByText(/TOPOLOGÍA ACTIVA · 46 NODOS/i)).toBeInTheDocument();

    expect(screen.getByRole('heading', { name: 'Cyberguard Chat' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'CVE and ATT&CK' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Report Generator' })).toBeInTheDocument();
  });

  it('navigates to chat, cve, and report modules when clicking portal cards', () => {
    const onNavigate = vi.fn();

    render(<HeroPage onNavigate={onNavigate} isDark={true} onToggleTheme={vi.fn()} />);

    fireEvent.click(screen.getByRole('button', { name: /Cyberguard Chat/i }));
    fireEvent.click(screen.getByRole('button', { name: /CVE and ATT&CK/i }));
    fireEvent.click(screen.getByRole('button', { name: /Report Generator/i }));

    expect(onNavigate).toHaveBeenNthCalledWith(1, 'chat');
    expect(onNavigate).toHaveBeenNthCalledWith(2, 'cve');
    expect(onNavigate).toHaveBeenNthCalledWith(3, 'report');
  });

  it('invokes theme toggle handler from top bar button', () => {
    const onToggleTheme = vi.fn();

    render(<HeroPage onNavigate={vi.fn()} isDark={true} onToggleTheme={onToggleTheme} />);

    const toggleBtn = screen.getByRole('button', { name: /Cambiar a modo claro/i });
    fireEvent.click(toggleBtn);
    expect(onToggleTheme).toHaveBeenCalledTimes(1);
  });
});
