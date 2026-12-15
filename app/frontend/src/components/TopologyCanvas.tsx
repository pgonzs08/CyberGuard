import { useEffect, useRef } from 'react';

interface TopologyCanvasProps {
  onCoordsChange?: (coordsText: string) => void;
}

interface MeshNode {
  x: number;
  y: number;
  vx: number;
  vy: number;
  radius: number;
  type: 'critical' | 'mitre' | 'host';
  label: string;
}

interface Pulse {
  ax: number;
  ay: number;
  bx: number;
  by: number;
  t: number;
  speed: number;
}

const NODE_COUNT = 46;
const LINK_DIST = 190;

export function TopologyCanvas({ onCoordsChange }: TopologyCanvasProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    let width = 0;
    let height = 0;
    let nodes: MeshNode[] = [];
    const pulses: Pulse[] = [];
    const mouse = { x: -9999, y: -9999, active: false };
    let rafId = 0;

    function resize() {
      if (!canvas || !ctx) return;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = canvas.clientWidth;
      height = canvas.clientHeight;
      canvas.width = width * dpr;
      canvas.height = height * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    function createNodes() {
      nodes = [];
      for (let i = 0; i < NODE_COUNT; i++) {
        const isCritical = i % 9 === 0;
        const isMitre = i % 5 === 0 && !isCritical;
        nodes.push({
          x: Math.random() * width,
          y: Math.random() * height,
          vx: (Math.random() - 0.5) * 0.45,
          vy: (Math.random() - 0.5) * 0.45,
          radius: isCritical ? 3.5 : isMitre ? 2.5 : 1.8,
          type: isCritical ? 'critical' : isMitre ? 'mitre' : 'host',
          label: isCritical ? 'CVE-2024-21626' : isMitre ? 'T1059.001' : '',
        });
      }
    }

    function spawnPulse(a: MeshNode, b: MeshNode) {
      if (pulses.length > 18) return;
      pulses.push({
        ax: a.x,
        ay: a.y,
        bx: b.x,
        by: b.y,
        t: 0,
        speed: 0.02 + Math.random() * 0.015,
      });
    }

    function draw() {
      if (!ctx) return;
      ctx.clearRect(0, 0, width, height);

      // Subtle tactical grid
      ctx.strokeStyle = 'rgba(69, 71, 72, 0.16)';
      ctx.lineWidth = 1;
      const gridStep = 64;
      for (let x = 0; x < width; x += gridStep) {
        ctx.beginPath();
        ctx.moveTo(x, 0);
        ctx.lineTo(x, height);
        ctx.stroke();
      }
      for (let y = 0; y < height; y += gridStep) {
        ctx.beginPath();
        ctx.moveTo(0, y);
        ctx.lineTo(width, y);
        ctx.stroke();
      }

      for (let i = 0; i < nodes.length; i++) {
        const n = nodes[i];
        if (!prefersReducedMotion) {
          n.x += n.vx;
          n.y += n.vy;
          if (n.x < 0 || n.x > width) n.vx *= -1;
          if (n.y < 0 || n.y > height) n.vy *= -1;
        }

        const dxM = mouse.x - n.x;
        const dyM = mouse.y - n.y;
        const distM = Math.hypot(dxM, dyM);
        if (mouse.active && distM < 220) {
          ctx.strokeStyle = `rgba(255, 242, 0, ${(1 - distM / 220) * 0.48})`;
          ctx.lineWidth = 1.2;
          ctx.beginPath();
          ctx.moveTo(n.x, n.y);
          ctx.lineTo(mouse.x, mouse.y);
          ctx.stroke();
        }

        for (let j = i + 1; j < nodes.length; j++) {
          const m = nodes[j];
          const dist = Math.hypot(n.x - m.x, n.y - m.y);
          if (dist < LINK_DIST) {
            const alpha = (1 - dist / LINK_DIST) * 0.35;
            ctx.strokeStyle =
              n.type === 'critical' || m.type === 'critical'
                ? `rgba(255, 242, 0, ${alpha})`
                : `rgba(134, 244, 244, ${alpha * 0.7})`;
            ctx.lineWidth = 1;
            ctx.beginPath();
            ctx.moveTo(n.x, n.y);
            ctx.lineTo(m.x, m.y);
            ctx.stroke();

            if (!prefersReducedMotion && Math.random() < 0.0012) {
              spawnPulse(n, m);
            }
          }
        }
      }

      for (let i = pulses.length - 1; i >= 0; i--) {
        const p = pulses[i];
        p.t += p.speed;
        if (p.t >= 1) {
          pulses.splice(i, 1);
          continue;
        }
        const px = p.ax + (p.bx - p.ax) * p.t;
        const py = p.ay + (p.by - p.ay) * p.t;
        ctx.fillStyle = '#FFF200';
        ctx.beginPath();
        ctx.arc(px, py, 2.2, 0, Math.PI * 2);
        ctx.fill();
      }

      for (const n of nodes) {
        ctx.fillStyle =
          n.type === 'critical' ? '#FFF200' : n.type === 'mitre' ? '#86F4F4' : '#959177';
        ctx.beginPath();
        ctx.arc(n.x, n.y, n.radius, 0, Math.PI * 2);
        ctx.fill();

        if (n.label) {
          ctx.font = '500 10px "Spline Sans Mono", monospace';
          ctx.fillStyle =
            n.type === 'critical' ? 'rgba(255, 242, 0, 0.75)' : 'rgba(134, 244, 244, 0.65)';
          ctx.fillText(n.label, n.x + 8, n.y + 3);
        }
      }

      if (!prefersReducedMotion) {
        rafId = requestAnimationFrame(draw);
      }
    }

    const handleResize = () => {
      resize();
      createNodes();
    };

    const handleMouseMove = (e: MouseEvent) => {
      if (!canvas) return;
      const rect = canvas.getBoundingClientRect();
      mouse.x = e.clientX - rect.left;
      mouse.y = e.clientY - rect.top;
      mouse.active = true;
      onCoordsChange?.(
        `VECTOR [${Math.round(mouse.x)}, ${Math.round(mouse.y)}] · ${NODE_COUNT} NODOS`
      );
    };

    const handleMouseLeave = () => {
      mouse.active = false;
    };

    window.addEventListener('resize', handleResize);
    window.addEventListener('mousemove', handleMouseMove);
    window.addEventListener('mouseleave', handleMouseLeave);

    resize();
    createNodes();
    draw();

    return () => {
      cancelAnimationFrame(rafId);
      window.removeEventListener('resize', handleResize);
      window.removeEventListener('mousemove', handleMouseMove);
      window.removeEventListener('mouseleave', handleMouseLeave);
    };
  }, [onCoordsChange]);

  return (
    <canvas
      ref={canvasRef}
      className="absolute inset-0 w-full h-full pointer-events-auto"
      aria-hidden="true"
    />
  );
}
