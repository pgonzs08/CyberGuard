export type PageRoute = 'hero' | 'chat' | 'cve' | 'report';

export interface ChatMessage {
  id: string;
  role: 'user' | 'agent';
  author?: string;
  agent?: string;
  text: string;
}

export interface Conversation {
  id: string;
  title: string;
  updated: string;
  messages: ChatMessage[];
}

export interface KnowledgeItem {
  id: string;
  kind: 'cve' | 'attack';
  title: string;
  tag: string;
  score: string;
  vector: string;
  summary: string;
  mechanism: string;
  mitigation: string;
  related: string[];
}

export interface ReportInfoOption {
  id: 'execSummary' | 'cveTable' | 'mitreMatrix' | 'remediation';
  label: string;
  checked: boolean;
}

export type ReportStyle = 'Ejecutivo' | 'Técnico' | 'Cumplimiento';

export const INITIAL_CONVERSATIONS: Conversation[] = [
  {
    id: 'conv-1',
    title: 'Auditoría Perimetral Q4',
    updated: 'Hace 4 min',
    messages: [
      {
        id: 'm1',
        role: 'user',
        author: 'Operador Red Team',
        text: 'Iniciad reconocimiento sobre el clúster `api-edge-prod`. Revisad si el runtime de contenedores es vulnerable a **CVE-2024-21626** y verificad acceso inicial vía **CVE-2023-4966**.',
      },
      {
        id: 'm2',
        role: 'agent',
        agent: 'Agente Recon',
        text: '### Hallazgos de superficie perimetral\n\nSe detectó un balanceador NetScaler ADC sin parchear expuesto en `443/tcp`:\n- **Vector crítico:** **CVE-2023-4966** (Citrix Bleed) permite volcado de memoria con tokens de sesión activos.\n- **Táctica asociada:** **T1190** (Exploit Public-Facing Application) para acceso inicial sin credenciales.\n\n```bash\ncurl -sk https://api-edge-prod/oauth/idp/.well-known/openid-configuration\n```',
      },
      {
        id: 'm3',
        role: 'agent',
        agent: 'Agente Exploit',
        text: '### Evaluación de escalada en contenedores\n\nConfirmado `runc v1.1.11` en los nodos worker. La condición **CVE-2024-21626** es explotable mediante `WORKDIR /proc/self/fd/8`.\n\nTras el escape del contenedor, el playbook sugiere ejecución por script (**T1059.001**) y persistencia mínima para validar impacto de auditoría.',
      },
    ],
  },
  {
    id: 'conv-2',
    title: 'Escalada en Cluster K8s',
    updated: 'Ayer · 18:40',
    messages: [
      {
        id: 'm4',
        role: 'user',
        author: 'Operador Red Team',
        text: 'Evaluad movimiento lateral desde el pod `worker-ingest` usando credenciales montadas y mapead las técnicas según **T1078**.',
      },
      {
        id: 'm5',
        role: 'agent',
        agent: 'Agente MITRE',
        text: '### Mapeo táctico de movimiento lateral\n\nEl ServiceAccount montado tiene permisos `cluster-admin` heredados:\n- **T1078** (Valid Accounts): Reutilización de token JWT de servicio.\n- **CVE-2024-21626**: Riesgo adicional de escape directo al host.',
      },
    ],
  },
  {
    id: 'conv-3',
    title: 'Phishing & Movimiento Lateral',
    updated: '06 Dic · 11:15',
    messages: [
      {
        id: 'm6',
        role: 'user',
        author: 'Operador Red Team',
        text: 'Generad payload de PowerShell ofuscado para validación de EDR bajo **T1059.001**.',
      },
      {
        id: 'm7',
        role: 'agent',
        agent: 'Agente Exploit',
        text: 'Simulación preparada bajo **T1059.001** con telemetría controlada para verificar alertas en el SIEM corporativo.',
      },
    ],
  },
];

export const KNOWLEDGE_BASE: KnowledgeItem[] = [
  {
    id: 'CVE-2024-21626',
    kind: 'cve',
    title: 'Fuga de descriptor de archivo en runc (Container Escape)',
    tag: 'CRÍTICA',
    score: 'CVSS 8.6',
    vector: 'CVSS:3.1/AV:L/AC:L/PR:N/UI:N/S:C/C:H/I:H/A:H',
    summary:
      'Una falla en runc <= 1.1.11 permite que un descriptor de archivo del sistema anfitrión permanezca abierto durante la inicialización del contenedor mediante WORKDIR /proc/self/fd/N.',
    mechanism:
      'Un atacante con capacidad de construir o ejecutar una imagen manipulada puede acceder al sistema de archivos del host fuera del chroot del contenedor, logrando ejecución arbitraria de código como root en el nodo.',
    mitigation:
      'Actualizar runc a la versión >= 1.1.12, habilitar perfiles seccomp estrictos y restringir capacidades CAP_SYS_ADMIN en clústeres Kubernetes.',
    related: ['T1611', 'T1059.001'],
  },
  {
    id: 'CVE-2023-4966',
    kind: 'cve',
    title: 'Citrix Bleed — Divulgación de memoria en NetScaler ADC',
    tag: 'CRÍTICA',
    score: 'CVSS 9.4',
    vector: 'CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:N',
    summary:
      'Desbordamiento de lectura en NetScaler ADC y Gateway cuando actúa como puerta de enlace VPN o servidor virtual AAA.',
    mechanism:
      'Enviando cabeceras Host sobredimensionadas al endpoint /oauth/idp/.well-known/openid-configuration, el servidor devuelve fragmentos de memoria adyacente que contienen cookies de sesión activas sin invalidar MFA.',
    mitigation:
      'Aplicar parches oficiales de NetScaler ADC, revocar todas las sesiones activas tras actualizar y monitorizar inicios de sesión desde IPs anómalas.',
    related: ['T1190', 'T1078'],
  },
  {
    id: 'T1059.001',
    kind: 'attack',
    title: 'Command and Scripting Interpreter: PowerShell',
    tag: 'Execution',
    score: 'MITRE ATT&CK',
    vector: 'Táctica: Execution · Plataformas: Windows',
    summary:
      'Los adversarios abusan de PowerShell para ejecutar comandos, scripts en memoria y cargas útiles sin escribir binarios en disco.',
    mechanism:
      'Mediante Invoke-Expression, argumentos codificados en Base64 (-EncodedCommand) o bypass de políticas de ejecución, los operadores red team automatizan enumeración de Active Directory y movimiento lateral.',
    mitigation:
      'Habilitar Script Block Logging (Event ID 4104), aplicar Constrained Language Mode y restringir PowerShell v2.',
    related: ['CVE-2024-21626', 'T1078'],
  },
  {
    id: 'T1190',
    kind: 'attack',
    title: 'Exploit Public-Facing Application',
    tag: 'Initial Access',
    score: 'MITRE ATT&CK',
    vector: 'Táctica: Initial Access · Plataformas: Linux, Windows, Cloud',
    summary:
      'Uso de vulnerabilidades de software en aplicaciones expuestas a Internet (APIs, VPNs, servidores web) para obtener punto de apoyo inicial.',
    mechanism:
      'Explotación directa de fallos de deserialización, SSRF, inyección SQL o fugas de memoria perimetral para ejecutar código o capturar credenciales de sesión.',
    mitigation:
      'Segmentación de red, WAF con reglas actualizadas, gestión prioritaria de parches en activos expuestos y pruebas continuas de Red Team.',
    related: ['CVE-2023-4966'],
  },
  {
    id: 'T1078',
    kind: 'attack',
    title: 'Valid Accounts',
    tag: 'Privilege Escalation',
    score: 'MITRE ATT&CK',
    vector: 'Táctica: Initial Access, Persistence, Privilege Escalation',
    summary:
      'Uso de credenciales legítimas o tokens de servicio comprometidos para operar dentro de la red sin activar alertas de fuerza bruta.',
    mechanism:
      'Reutilización de tokens JWT de ServiceAccount en Kubernetes o sesiones robadas vía Citrix Bleed para escalar privilegios y moverse lateralmente.',
    mitigation:
      'Rotación automática de secretos, principio de mínimo privilegio (RBAC) y detección de anomalías de comportamiento por identidad.',
    related: ['CVE-2023-4966', 'T1059.001'],
  },
  {
    id: 'CVE-2024-3094',
    kind: 'cve',
    title: 'Puerta trasera en XZ Utils (liblzma)',
    tag: 'CRÍTICA',
    score: 'CVSS 10.0',
    vector: 'CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:C/C:H/I:H/A:H',
    summary:
      'Código malicioso inyectado en las versiones 5.6.0 y 5.6.1 de xz/liblzma que intercepta la autenticación SSH en sistemas Linux afectados.',
    mechanism:
      'Modifica RSA_public_decrypt en OpenSSH enlazado con systemd para permitir ejecución remota de comandos previos a la autenticación mediante clave Ed448 específica.',
    mitigation:
      'Degradar inmediatamente a xz 5.4.x o versiones limpias verificadas y auditar integridad de paquetes en imágenes base.',
    related: ['T1190'],
  },
];

export const INITIAL_REPORT_INFO_OPTIONS: ReportInfoOption[] = [
  { id: 'execSummary', label: 'Resumen ejecutivo y métricas de riesgo', checked: true },
  { id: 'cveTable', label: 'Desglose técnico de CVEs detectados', checked: true },
  { id: 'mitreMatrix', label: 'Mapeo de técnicas MITRE ATT&CK', checked: true },
  { id: 'remediation', label: 'Plan de remediación priorizado', checked: true },
];
