import React, { useState, useEffect, useRef } from 'react';

// SVG Icons
const PlayIcon = () => (
  <svg className="w-5 h-5 fill-current" viewBox="0 0 24 24"><path d="M23.498 6.186a3.016 3.016 0 0 0-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 0 0 .502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 0 0 2.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 0 0 2.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12l-6.273 3.568z"/></svg>
);

const SparklesIcon = () => (
  <svg className="w-4 h-4 text-amber-300" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M5 3v4M3 5h4M6 17v4m-2-2h4m5-16l2.286 6.857L21 12l-5.714 2.143L13 21l-2.286-6.857L5 12l5.714-2.143L13 3z"/></svg>
);

const LinkIcon = () => (
  <svg className="w-4 h-4 text-slate-500 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M13.828 10.172a4 4 0 00-5.656 0l-4 4a4 4 0 105.656 5.656l1.102-1.101m-.758-4.899a4 4 0 005.656 0l4-4a4 4 0 00-5.656-5.656l-1.1 1.1"/></svg>
);

const SpinnerIcon = () => (
  <svg className="w-4 h-4 animate-spin" fill="none" viewBox="0 0 24 24">
    <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="3"></circle>
    <path className="opacity-90" fill="currentColor" d="M4 12a8 8 0 018-8v3a5 5 0 00-5 5H4z"></path>
  </svg>
);

// Fallback Markdown parser for tables, lists, headers, <br>, and bold text
function parseFallbackMarkdown(rawText) {
  if (!rawText) return '';

  const text = String(rawText).replace(/\r\n/g, '\n');
  const lines = text.split('\n');
  const out = [];
  let inTable = false;
  let tableHeaders = [];
  let tableRows = [];
  let inList = false;
  let listType = null;

  const formatInline = (str) => {
    if (!str) return '';
    return str
      .replace(/&(?!amp;|lt;|gt;)/g, '&amp;')
      .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
      .replace(/\*([^*]+)\*/g, '<em>$1</em>')
      .replace(/`([^`]+)`/g, '<code>$1</code>')
      .replace(/&lt;br\s*\/?&gt;/gi, '<br/>')
      .replace(/<br\s*\/?>/gi, '<br/>');
  };

  const flushTable = () => {
    if (!inTable) return;
    let html = '<div class="table-wrapper"><table>';
    if (tableHeaders.length > 0) {
      html += '<thead><tr>';
      tableHeaders.forEach(h => {
        html += `<th>${formatInline(h)}</th>`;
      });
      html += '</tr></thead>';
    }
    if (tableRows.length > 0) {
      html += '<tbody>';
      tableRows.forEach(row => {
        html += '<tr>';
        row.forEach(cell => {
          html += `<td>${formatInline(cell)}</td>`;
        });
        html += '</tr>';
      });
      html += '</tbody>';
    }
    html += '</table></div>';
    out.push(html);
    inTable = false;
    tableHeaders = [];
    tableRows = [];
  };

  const flushList = () => {
    if (!inList) return;
    out.push(`</${listType}>`);
    inList = false;
    listType = null;
  };

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i].trim();

    // Check if line is a table row: contains pipes and starts or ends with pipe
    const isTableRow = line.includes('|') && (line.startsWith('|') || line.endsWith('|'));
    const isSeparatorRow = isTableRow && /^\|?(\s*:?-+:?\s*\|)+\s*:?-+:?\s*\|?$/.test(line);

    if (isTableRow) {
      flushList();
      const cells = line.split('|').map(c => c.trim()).filter((c, idx, arr) => {
        if ((idx === 0 || idx === arr.length - 1) && c === '') return false;
        return true;
      });

      if (!inTable) {
        inTable = true;
        tableHeaders = cells;
      } else if (isSeparatorRow) {
        continue;
      } else {
        tableRows.push(cells);
      }
      continue;
    } else {
      flushTable();
    }

    // Horizontal rule
    if (/^---+$|^___+$|^\*\*\*+$/.test(line)) {
      flushList();
      out.push('<hr/>');
      continue;
    }

    // Headings
    if (line.startsWith('#### ')) {
      flushList();
      out.push(`<h4>${formatInline(line.substring(5))}</h4>`);
      continue;
    }
    if (line.startsWith('### ')) {
      flushList();
      out.push(`<h3>${formatInline(line.substring(4))}</h3>`);
      continue;
    }
    if (line.startsWith('## ')) {
      flushList();
      out.push(`<h2>${formatInline(line.substring(3))}</h2>`);
      continue;
    }
    if (line.startsWith('# ')) {
      flushList();
      out.push(`<h1>${formatInline(line.substring(2))}</h1>`);
      continue;
    }

    // Blockquote
    if (line.startsWith('> ')) {
      flushList();
      out.push(`<blockquote>${formatInline(line.substring(2))}</blockquote>`);
      continue;
    }

    // Lists
    if (/^[-*•]\s+/.test(line)) {
      if (!inList || listType !== 'ul') {
        flushList();
        inList = true;
        listType = 'ul';
        out.push('<ul>');
      }
      out.push(`<li>${formatInline(line.replace(/^[-*•]\s+/, ''))}</li>`);
      continue;
    }
    if (/^\d+\.\s+/.test(line)) {
      if (!inList || listType !== 'ol') {
        flushList();
        inList = true;
        listType = 'ol';
        out.push('<ol>');
      }
      out.push(`<li>${formatInline(line.replace(/^\d+\.\s+/, ''))}</li>`);
      continue;
    }

    // Empty line
    if (!line) {
      flushList();
      continue;
    }

    // Paragraph
    flushList();
    out.push(`<p>${formatInline(line)}</p>`);
  }

  flushTable();
  flushList();

  return out.join('\n');
}

// High performance Markdown & HTML Renderer
function MarkdownRenderer({ content, className = '' }) {
  const getHtml = () => {
    if (!content) return '';
    if (typeof window !== 'undefined' && window.marked) {
      try {
        window.marked.setOptions({
          gfm: true,
          breaks: true
        });
        let parsed = window.marked.parse(content);
        parsed = parsed.replace(/<table(\s*[^>]*)>/g, '<div class="table-wrapper"><table$1>').replace(/<\/table>/g, '</table></div>');
        return parsed;
      } catch (e) {
        console.warn('Marked parse error, using fallback:', e);
      }
    }
    return parseFallbackMarkdown(content);
  };

  return (
    <div
      className={`markdown-content ${className}`}
      dangerouslySetInnerHTML={{ __html: getHtml() }}
    />
  );
}

// Client-side YouTube ID extractor for 0ms instant split-screen open
function extractVideoIdClient(urlOrId) {
  if (!urlOrId) return '';
  const text = String(urlOrId).trim().replace(/^["']|["']$/g, '');
  if (/^[a-zA-Z0-9_-]{11}$/.test(text)) return text;
  const patterns = [
    /(?:v=|\/v\/|youtu\.be\/|\/embed\/|\/shorts\/)([a-zA-Z0-9_-]{11})/,
    /[\?&]v=([a-zA-Z0-9_-]{11})/,
  ];
  for (const p of patterns) {
    const m = text.match(p);
    if (m) return m[1];
  }
  return '';
}

export default function App() {
  const [groqApiKey, setGroqApiKey] = useState('');
  const [selectedModel, setSelectedModel] = useState('openai/gpt-oss-20b');
  const [appLanguage, setAppLanguage] = useState('en'); // 'en' | 'hi'
  const [isSettingsOpen, setIsSettingsOpen] = useState(false);
  const [testingGroq, setTestingGroq] = useState(false);
  const [testGroqResult, setTestGroqResult] = useState(null);

  // Video state
  const [videoUrl, setVideoUrl] = useState('');
  const [manualTranscript, setManualTranscript] = useState('');
  const [showManualInput, setShowManualInput] = useState(false);
  const [loading, setLoading] = useState(false);
  const [regeneratingQuiz, setRegeneratingQuiz] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  // Session data
  const [sessionData, setSessionData] = useState(null);
  const [activeTab, setActiveTab] = useState('overview');
  const [videoSeek, setVideoSeek] = useState({ start: 0, autoplay: 0, key: 0 });

  // Chat state
  const [chatMessages, setChatMessages] = useState([]);
  const [inputQuery, setInputQuery] = useState('');
  const [chatLoading, setChatLoading] = useState(false);
  const chatEndRef = useRef(null);

  // Quiz state
  const [selectedAnswers, setSelectedAnswers] = useState({});
  const streamRunRef = useRef(0);

  useEffect(() => {
    const saved = localStorage.getItem('GROQ_API_KEY');
    if (saved) setGroqApiKey(saved);
  }, []);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [chatMessages, chatLoading]);

  const handleSaveSettings = () => {
    localStorage.setItem('GROQ_API_KEY', groqApiKey);
    setIsSettingsOpen(false);
  };

  const handleProcessVideo = async (e, overrideUrl = null) => {
    if (e) e.preventDefault();
    const targetUrl = (overrideUrl !== null ? overrideUrl : videoUrl).trim();
    if (!targetUrl) return;

    const runId = ++streamRunRef.current;
    const optimisticVid = extractVideoIdClient(targetUrl);
    const hadReadySession = Boolean(sessionData?.overview);

    setErrorMsg('');
    setLoading(true);
    setShowManualInput(false);

    // 0ms Instant Split-Screen reveal when a valid YouTube link is pasted/submitted
    if (optimisticVid) {
      setSessionData(prev => ({
        session_id: prev?.video_id === optimisticVid ? prev.session_id : null,
        video_id: optimisticVid,
        language: prev?.video_id === optimisticVid ? prev.language : null,
        snippets_count: prev?.video_id === optimisticVid ? prev.snippets_count : 0,
        rag_ready: prev?.video_id === optimisticVid ? prev.rag_ready : false,
        overview: null,
        quiz: null,
      }));
      setVideoSeek({ start: 0, autoplay: 0, key: 0 });
      setSelectedAnswers({});
      setChatMessages([]);
      setActiveTab('overview');
    }

    try {
      const res = await fetch('/api/process-video-stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          url_or_id: targetUrl,
          groq_api_key: groqApiKey,
          model_name: selectedModel,
          manual_transcript: manualTranscript.trim() || null,
          language: appLanguage
        })
      });

      if (!res.ok || !res.body) {
        const errData = await res.json().catch(() => ({}));
        if (res.status === 422) setShowManualInput(true);
        throw new Error(errData.detail || 'Failed to process video');
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        if (streamRunRef.current !== runId) return;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop() || '';

        for (const rawLine of lines) {
          const line = rawLine.trim();
          if (!line) continue;
          const evt = JSON.parse(line);
          if (streamRunRef.current !== runId) return;

          if (evt.type === 'error') {
            if (evt.status === 422) setShowManualInput(true);
            throw new Error(evt.detail || 'Failed to process video');
          } else if (evt.type === 'session') {
            setSessionData(prev => ({
              ...(prev || {}),
              session_id: evt.session_id,
              video_id: evt.video_id,
              language: evt.language,
              snippets_count: evt.snippets_count,
              rag_ready: Boolean(evt.rag_ready),
            }));
          } else if (evt.type === 'overview') {
            setSessionData(prev => (prev ? { ...prev, overview: evt.overview } : prev));
          } else if (evt.type === 'quiz') {
            setSessionData(prev => (prev ? { ...prev, quiz: evt.quiz } : prev));
          } else if (evt.type === 'rag_ready') {
            setSessionData(prev => (prev ? { ...prev, rag_ready: true } : prev));
          }
        }
      }
    } catch (err) {
      if (streamRunRef.current !== runId) return;
      if (!hadReadySession) {
        setSessionData(prev => (prev?.overview ? prev : null));
      }
      setErrorMsg(err.message);
      if (err.message.includes('Groq API Key')) {
        setIsSettingsOpen(true);
      }
    } finally {
      if (streamRunRef.current === runId) {
        setLoading(false);
      }
    }
  };

  const handleSendMessage = async (msgText) => {
    const text = msgText || inputQuery;
    if (!text.trim() || !sessionData?.session_id || chatLoading) return;

    const cleanHistory = chatMessages
      .filter(m => typeof m.content === 'string' && m.content.trim() && !m.content.startsWith('⚠️'))
      .map(m => ({
        role: m.role,
        content: m.content
      }));

    const updated = [...chatMessages, { role: 'user', content: text }];
    setChatMessages(updated);
    setInputQuery('');
    setChatLoading(true);

    try {
      const res = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          session_id: sessionData.session_id,
          query: text,
          groq_api_key: groqApiKey,
          model_name: selectedModel,
          chat_history: cleanHistory,
          language: appLanguage
        })
      });

      const data = await res.json();
      if (!res.ok) {
        let errorText = 'Chat query failed';
        if (typeof data.detail === 'string') {
          errorText = data.detail;
        } else if (Array.isArray(data.detail)) {
          errorText = data.detail.map(d => d.msg || JSON.stringify(d)).join(', ');
        } else if (data.detail) {
          errorText = JSON.stringify(data.detail);
        }
        throw new Error(errorText);
      }

      setChatMessages(prev => [
        ...prev,
        { role: 'assistant', content: data.answer, citations: data.citations }
      ]);
    } catch (err) {
      setChatMessages(prev => [
        ...prev,
        {
          role: 'assistant',
          content: appLanguage === 'en'
            ? `⚠️ Error: ${err.message}`
            : `⚠️ त्रुटि: ${err.message}`
        }
      ]);
    } finally {
      setChatLoading(false);
    }
  };

  const handleRegenerateQuiz = async () => {
    if (!sessionData?.session_id) return;
    setRegeneratingQuiz(true);
    try {
      const res = await fetch('/api/generate-quiz', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          session_id: sessionData.session_id,
          groq_api_key: groqApiKey,
          model_name: selectedModel,
          num_questions: 5,
          language: appLanguage
        })
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Quiz generation failed');
      setSessionData(prev => ({ ...prev, quiz: data.quiz }));
      setSelectedAnswers({});
    } catch (err) {
      alert(`Error: ${err.message}`);
    } finally {
      setRegeneratingQuiz(false);
    }
  };

  return (
    <div className="min-h-screen flex flex-col bg-[#0a0d14] ambient-bg">
      
      {/* Header */}
      <header className="sticky top-0 z-40 border-b border-slate-800/80 bg-[#0a0d14]/85 backdrop-blur-md">
        <div className="max-w-[1440px] mx-auto px-4 sm:px-6 h-16 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-tr from-red-600 to-rose-500 flex items-center justify-center text-white shadow-lg shadow-red-500/20">
              <PlayIcon />
            </div>
            <div>
              <span className="font-extrabold text-lg text-white tracking-tight">YouTube AI Agent</span>
            </div>
          </div>

          <div className="flex items-center gap-3">
            {/* Language Switcher Toggle */}
            <div className="flex items-center p-1 rounded-xl bg-slate-900 border border-slate-800 text-xs font-semibold shadow-inner">
              <button
                type="button"
                onClick={() => setAppLanguage('en')}
                className={`px-3 py-1 rounded-lg transition-all ${
                  appLanguage === 'en'
                    ? 'bg-red-600 text-white shadow-md shadow-red-600/30 font-bold'
                    : 'text-slate-400 hover:text-white'
                }`}
              >
                🇬🇧 English
              </button>
              <button
                type="button"
                onClick={() => setAppLanguage('hi')}
                className={`px-3 py-1 rounded-lg transition-all ${
                  appLanguage === 'hi'
                    ? 'bg-red-600 text-white shadow-md shadow-red-600/30 font-bold'
                    : 'text-slate-400 hover:text-white'
                }`}
              >
                🇮🇳 हिन्दी
              </button>
            </div>

            <button
              onClick={() => { setTestGroqResult(null); setIsSettingsOpen(true); }}
              className={`px-3 py-1.5 rounded-lg border text-xs font-medium flex items-center gap-1.5 transition ${
                groqApiKey
                  ? 'bg-emerald-950/40 border-emerald-800/60 text-emerald-300'
                  : 'bg-amber-950/40 border-amber-700/60 text-amber-300 animate-pulse'
              }`}
            >
              <span>{groqApiKey ? '✓ Groq Active' : '⚙️ Set Groq Key'}</span>
            </button>
          </div>
        </div>
      </header>

      {/* Settings Modal */}
      {isSettingsOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm">
          <div className="w-full max-w-md bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-2xl relative">
            <h3 className="text-lg font-bold text-white mb-1 flex items-center gap-2">
              <span>⚙️</span> {appLanguage === 'en' ? 'Settings & API Configuration' : 'सेटिंग्स और API कॉन्फ़िगरेशन'}
            </h3>
            <p className="text-xs text-slate-400 mb-4">
              {appLanguage === 'en'
                ? 'Enter Groq API Key (Free on console.groq.com)'
                : 'Groq API Key दर्ज करें (Free on console.groq.com)'}
            </p>

            <div className="space-y-4">
              <div>
                <label className="block text-xs font-semibold text-slate-200 mb-1">
                  {appLanguage === 'en' ? 'Groq API Key' : 'Groq API Key'}
                </label>
                <input
                  type="password"
                  placeholder="gsk_..."
                  value={groqApiKey}
                  onChange={(e) => { setGroqApiKey(e.target.value); setTestGroqResult(null); }}
                  className="w-full px-3.5 py-2.5 rounded-xl bg-slate-950 border border-slate-700 text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:border-red-500"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-200 mb-1">
                  {appLanguage === 'en' ? 'Model Selection (Active on your Groq)' : 'मॉडल चुनें (Groq पर सक्रिय)'}
                </label>
                <select
                  value={selectedModel}
                  onChange={(e) => { setSelectedModel(e.target.value); setTestGroqResult(null); }}
                  className="w-full px-3.5 py-2.5 rounded-xl bg-slate-950 border border-slate-700 text-sm text-slate-100 focus:outline-none focus:border-red-500"
                >
                  <option value="openai/gpt-oss-20b">OpenAI GPT-OSS 20B (Recommended - Fast & High Rate Limits)</option>
                  <option value="openai/gpt-oss-120b">OpenAI GPT-OSS 120B (High Quality)</option>
                  <option value="qwen/qwen3.8-27b">Qwen 3.8 27B</option>
                </select>
              </div>

              {testGroqResult && (
                <div className={`p-2.5 rounded-xl text-xs ${testGroqResult.success ? 'bg-emerald-950/60 border border-emerald-700 text-emerald-200' : 'bg-rose-950/60 border border-rose-700 text-rose-200'}`}>
                  {testGroqResult.message}
                </div>
              )}

              <div className="flex items-center justify-between pt-2">
                <button
                  type="button"
                  disabled={testingGroq || !groqApiKey}
                  onClick={async () => {
                    setTestingGroq(true);
                    setTestGroqResult(null);
                    try {
                      const r = await fetch('/api/test-groq', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ groq_api_key: groqApiKey, model_name: selectedModel })
                      });
                      const d = await r.json();
                      setTestGroqResult(d);
                    } catch (err) {
                      setTestGroqResult({ success: false, message: err.message });
                    } finally {
                      setTestingGroq(false);
                    }
                  }}
                  className="px-3 py-2 rounded-xl text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-300 disabled:opacity-50"
                >
                  {testingGroq
                    ? (appLanguage === 'en' ? 'Testing...' : 'जाँच हो रही है...')
                    : (appLanguage === 'en' ? '⚡ Test Connection' : '⚡ कनेक्शन जाँचें')}
                </button>

                <div className="flex gap-2">
                  <button
                    onClick={() => setIsSettingsOpen(false)}
                    className="px-3 py-2 rounded-xl text-xs text-slate-400 hover:text-white"
                  >
                    {appLanguage === 'en' ? 'Close' : 'बंद करें'}
                  </button>
                  <button
                    onClick={handleSaveSettings}
                    className="px-4 py-2 rounded-xl text-xs font-semibold bg-red-600 hover:bg-red-500 text-white shadow-lg shadow-red-600/30"
                  >
                    {appLanguage === 'en' ? 'Save Settings' : 'सेव करें'}
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Main Content */}
      <main className="flex-1 max-w-[1440px] w-full mx-auto px-4 sm:px-6 py-6">
        
        {/* Hero */}
        {!sessionData && (
          <div className="text-center max-w-3xl mx-auto pt-8 sm:pt-12 mb-8 animate-fade-up">
            <div className="inline-flex items-center gap-1.5 px-3.5 py-1 rounded-full bg-red-950/50 border border-red-800/50 text-red-300 text-xs font-semibold mb-4 shadow-sm shadow-red-950/40">
              <SparklesIcon /> YouTube AI Intelligent Agent
            </div>
            <h1 className="text-3xl sm:text-5xl font-extrabold text-white tracking-tight leading-tight mb-3.5">
              {appLanguage === 'en' ? (
                <>Understand Any Video & <span className="gradient-text">Test Your Learning</span></>
              ) : (
                <>वीडियो में क्या पढ़ाया है समझें & <span className="gradient-text">सीख की जाँच करें</span></>
              )}
            </h1>
            <p className="text-sm sm:text-base text-slate-400 max-w-2xl mx-auto leading-relaxed">
              {appLanguage === 'en'
                ? 'Paste any YouTube URL — The Agent breaks down what was taught, quizzes you on core concepts, and answers any question!'
                : 'किसी भी YouTube वीडियो का URL दें — Agent बताएगा कि क्या पढ़ाया गया है, आपसे प्रश्न पूछेगा, और आपके हर सवाल का सटीक जवाब देगा!'}
            </p>
          </div>
        )}

        {/* Video Input Bar */}
        <div className="max-w-4xl mx-auto mb-6">
          <form onSubmit={handleProcessVideo} className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2 p-2 rounded-2xl bg-slate-900/90 border border-slate-800 shadow-2xl shadow-black/50 focus-within:border-red-500/60 focus-within:ring-2 focus-within:ring-red-500/15 transition-all">
            <div className="flex-1 flex items-center gap-2.5 pl-3 pr-2">
              <LinkIcon />
              <input
                type="text"
                placeholder={appLanguage === 'en' ? "Paste YouTube Video URL (auto-starts instantly!)" : "YouTube वीडियो URL पेस्ट करें (तुरंत शुरू होगा!)"}
                value={videoUrl}
                onChange={(e) => { setVideoUrl(e.target.value); setManualTranscript(''); setShowManualInput(false); }}
                onPaste={(e) => {
                  const pasted = e.clipboardData?.getData('text')?.trim();
                  if (pasted && extractVideoIdClient(pasted) && !loading) {
                    setVideoUrl(pasted);
                    setManualTranscript('');
                    setShowManualInput(false);
                    setTimeout(() => handleProcessVideo(null, pasted), 0);
                  }
                }}
                disabled={loading}
                className="flex-1 py-2.5 bg-transparent text-sm text-slate-100 placeholder-slate-500 focus:outline-none"
              />
              {videoUrl && !loading && (
                <button
                  type="button"
                  onClick={() => { setVideoUrl(''); setManualTranscript(''); setShowManualInput(false); setErrorMsg(''); }}
                  title="Clear URL"
                  className="text-slate-500 hover:text-slate-300 text-xs px-1.5 py-1 rounded-md hover:bg-slate-800 transition"
                >
                  ✕
                </button>
              )}
            </div>
            <button
              type="submit"
              disabled={loading || !videoUrl.trim()}
              className="px-6 py-3 rounded-xl bg-gradient-to-r from-red-600 to-rose-600 hover:from-red-500 hover:to-rose-500 text-white font-semibold text-sm shadow-lg shadow-red-600/25 disabled:opacity-50 flex items-center justify-center gap-2 transition-all cursor-pointer"
            >
              {loading ? <><SpinnerIcon /><span>{appLanguage === 'en' ? 'Processing Video...' : 'प्रोसेस हो रहा है...'}</span></> : <span>⚡ {appLanguage === 'en' ? 'Process Video' : 'वीडियो प्रोसेस करें'}</span>}
            </button>
          </form>

          {loading && !sessionData && (
            <div className="mt-4 flex flex-wrap items-center justify-center gap-2 text-[11px] text-slate-400 animate-fade-up">
              <span className="px-2.5 py-1 rounded-full bg-slate-900 border border-slate-800 flex items-center gap-1.5">
                <span className="w-1.5 h-1.5 rounded-full bg-red-500 animate-ping" />
                {appLanguage === 'en' ? 'Fetching transcript' : 'ट्रांसक्रिप्ट लोड हो रहा है'}
              </span>
              <span className="text-slate-600">→</span>
              <span className="px-2.5 py-1 rounded-full bg-slate-900 border border-slate-800">
                {appLanguage === 'en' ? 'Indexing FAISS vectors' : 'FAISS वेक्टर इंडेक्स'}
              </span>
              <span className="text-slate-600">→</span>
              <span className="px-2.5 py-1 rounded-full bg-slate-900 border border-slate-800">
                {appLanguage === 'en' ? 'Generating breakdown & quiz' : 'सारांश और क्विज़ तैयार'}
              </span>
            </div>
          )}
        </div>

        {errorMsg && (
          <div className="max-w-4xl mx-auto mb-4 p-4 rounded-xl bg-rose-950/40 border border-rose-800 text-rose-300 text-xs flex flex-wrap items-center justify-between gap-2">
            <span>⚠️ {errorMsg}</span>
            <div className="flex items-center gap-3">
              {!showManualInput && (
                <button
                  type="button"
                  onClick={() => setShowManualInput(true)}
                  className="px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 font-semibold"
                >
                  {appLanguage === 'en' ? '📋 Paste Transcript' : '📋 ट्रांसक्रिप्ट पेस्ट करें'}
                </button>
              )}
              <button onClick={() => setErrorMsg('')} className="underline">Dismiss</button>
            </div>
          </div>
        )}

        {showManualInput && (
          <div className="max-w-4xl mx-auto mb-6 p-4 rounded-2xl bg-slate-900 border border-slate-800 shadow-xl space-y-3">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="text-xs font-bold text-white">
                  {appLanguage === 'en' ? '📋 Manual Transcript Fallback' : '📋 मैनुअल ट्रांसक्रिप्ट (वैकल्पिक)'}
                </h3>
                <p className="text-[11px] text-slate-400 mt-0.5">
                  {appLanguage === 'en'
                    ? 'On YouTube: click "...more" in description → "Show transcript" → copy & paste below (timestamps are automatically preserved!).'
                    : 'YouTube वीडियो के Description में "...more" → "Show transcript" पर क्लिक करें, पूरा टेक्स्ट कॉपी कर यहाँ पेस्ट करें।'}
                </p>
              </div>
              <button
                type="button"
                onClick={() => { setShowManualInput(false); setManualTranscript(''); }}
                className="text-xs text-slate-400 hover:text-white px-2 py-1"
              >
                ✕ {appLanguage === 'en' ? 'Close' : 'बंद करें'}
              </button>
            </div>
            <textarea
              rows={5}
              value={manualTranscript}
              onChange={(e) => setManualTranscript(e.target.value)}
              placeholder={appLanguage === 'en' ? "0:00\nWelcome to this video...\n0:15\nToday we will cover..." : "0:00\nवीडियो का ट्रांसक्रिप्ट यहाँ पेस्ट करें..."}
              className="w-full p-3 rounded-xl bg-slate-950 border border-slate-800 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-red-500 font-mono"
            />
            <div className="flex justify-end">
              <button
                type="button"
                disabled={loading || !videoUrl.trim() || !manualTranscript.trim()}
                onClick={handleProcessVideo}
                className="px-4 py-2 rounded-xl bg-gradient-to-r from-red-600 to-rose-600 hover:from-red-500 hover:to-rose-500 text-white text-xs font-semibold shadow-lg shadow-red-600/25 disabled:opacity-50"
              >
                {loading
                  ? (appLanguage === 'en' ? 'Processing...' : 'प्रोसेस हो रहा है...')
                  : (appLanguage === 'en' ? '⚡ Process With Manual Transcript' : '⚡ मैनुअल ट्रांसक्रिप्ट के साथ चलाएँ')}
              </button>
            </div>
          </div>
        )}

        {/* Split Screen View */}
        {sessionData && (
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start animate-fade-up">
            
            {/* Left: Video Player */}
            <div className="lg:col-span-6 space-y-4 lg:sticky lg:top-20">
              <div className="bg-slate-900/90 border border-slate-800/90 rounded-2xl overflow-hidden shadow-2xl shadow-black/50">
                <div className="relative pt-[56.25%] bg-black">
                  <iframe
                    key={`${sessionData.video_id}-${videoSeek.key}`}
                    src={`https://www.youtube.com/embed/${sessionData.video_id}?rel=0${videoSeek.start > 0 ? `&start=${videoSeek.start}&autoplay=${videoSeek.autoplay}` : ''}`}
                    title="YouTube Player"
                    className="absolute inset-0 w-full h-full border-0"
                    allow="autoplay; encrypted-media"
                    allowFullScreen
                  />
                </div>
                <div className="px-4 py-3 border-t border-slate-800/80 bg-slate-950/50 flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-slate-400">ID: {sessionData.video_id}</span>
                    {sessionData.language && (
                      <span className="px-2 py-0.5 rounded-md bg-slate-900 border border-slate-800 text-[10px] text-slate-300">
                        {sessionData.language}
                      </span>
                    )}
                    {sessionData.snippets_count > 0 && (
                      <span className="px-2 py-0.5 rounded-md bg-emerald-950/40 border border-emerald-800/50 text-[10px] text-emerald-300">
                        {sessionData.snippets_count} segments indexed
                      </span>
                    )}
                  </div>
                  {videoSeek.start > 0 && (
                    <button
                      type="button"
                      onClick={() => setVideoSeek(prev => ({ start: 0, autoplay: 0, key: prev.key + 1 }))}
                      className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-[11px] text-slate-300 transition"
                    >
                      ↺ 00:00
                    </button>
                  )}
                </div>
              </div>
            </div>

            {/* Right: Tabs */}
            <div className="lg:col-span-6">
              
              {/* Tab Selector with Universal Reload Button */}
              <div className="flex flex-wrap items-center justify-between gap-2 p-1.5 rounded-2xl bg-slate-900 border border-slate-800 mb-5 text-xs font-semibold">
                
                {/* Left: 3 Tabs (1. Overview -> 2. Chat With Video -> 3. Agent Quiz) */}
                <div className="flex items-center gap-1.5 overflow-x-auto">
                  <button
                    onClick={() => setActiveTab('overview')}
                    className={`px-4 py-2.5 rounded-xl transition ${activeTab === 'overview' ? 'bg-red-600 text-white shadow-lg shadow-red-600/30' : 'text-slate-400 hover:text-white'}`}
                  >
                    {appLanguage === 'en' ? '📚 What Was Taught (Overview)' : '📚 क्या सिखाया गया है (Overview)'}
                  </button>

                  {/* 2nd Place: Chat With Video */}
                  <button
                    onClick={() => setActiveTab('chat')}
                    className={`px-4 py-2.5 rounded-xl transition ${activeTab === 'chat' ? 'bg-red-600 text-white shadow-lg shadow-red-600/30' : 'text-slate-400 hover:text-white'}`}
                  >
                    {appLanguage === 'en' ? '💬 Chat With Video' : '💬 वीडियो से चैट करें'}
                  </button>

                  {/* 3rd Place: Agent Quiz */}
                  <button
                    onClick={() => setActiveTab('quiz')}
                    className={`px-4 py-2.5 rounded-xl transition ${activeTab === 'quiz' ? 'bg-red-600 text-white shadow-lg shadow-red-600/30' : 'text-slate-400 hover:text-white'}`}
                  >
                    {appLanguage === 'en'
                      ? `🧠 Agent Quiz (${sessionData.quiz ? sessionData.quiz.length : '...'})`
                      : `🧠 सीख की जाँच (${sessionData.quiz ? sessionData.quiz.length : '...'})`}
                  </button>
                </div>

                {/* Right: Universal Reload Button */}
                <button
                  onClick={() => handleProcessVideo(null)}
                  disabled={loading}
                  className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700/90 border border-slate-700 text-xs text-red-400 hover:text-red-300 font-semibold shadow transition whitespace-nowrap disabled:opacity-50"
                  title={appLanguage === 'en' ? 'Re-analyze video in current language' : 'वर्तमान भाषा में पुनः विश्लेषण करें'}
                >
                  <span>{loading ? '⏳' : '🔄'}</span>
                  <span>{appLanguage === 'en' ? 'Reload / Re-analyze' : 'हिन्दी में पुनः विश्लेषण करें'}</span>
                </button>
              </div>

              {/* Overview Tab */}
              {activeTab === 'overview' && (
                <div className="p-6 rounded-2xl bg-slate-900/75 border border-slate-800/90 shadow-xl space-y-4 text-sm leading-relaxed text-slate-200 animate-fade-up">
                  <div className="pb-3 border-b border-slate-800/80 flex items-center justify-between">
                    <h2 className="text-base font-bold text-white flex items-center gap-2">
                      <span>🎯</span>
                      <span>{appLanguage === 'en' ? 'Video Content Breakdown (What Was Taught)' : 'वीडियो का सम्पूर्ण विश्लेषण (कंटेंट व सीख)'}</span>
                    </h2>
                    {!sessionData.overview && (
                      <span className="text-[11px] text-amber-300 flex items-center gap-1.5">
                        <SpinnerIcon /> {appLanguage === 'en' ? 'Analyzing...' : 'विश्लेषण जारी...'}
                      </span>
                    )}
                  </div>
                  {sessionData.overview ? (
                    <MarkdownRenderer content={sessionData.overview} />
                  ) : (
                    <div className="space-y-3 py-2 animate-pulse">
                      <div className="h-4 bg-slate-800 rounded w-1/3"></div>
                      <div className="h-3 bg-slate-800/80 rounded w-full"></div>
                      <div className="h-3 bg-slate-800/80 rounded w-5/6"></div>
                      <div className="h-4 bg-slate-800 rounded w-2/5 mt-4"></div>
                      <div className="h-3 bg-slate-800/80 rounded w-11/12"></div>
                      <div className="h-3 bg-slate-800/80 rounded w-4/5"></div>
                      <div className="h-24 bg-slate-800/50 rounded-xl w-full mt-3"></div>
                    </div>
                  )}
                </div>
              )}

              {/* Quiz Tab */}
              {activeTab === 'quiz' && (() => {
                const quizList = sessionData.quiz || [];
                const answeredCount = Object.keys(selectedAnswers).length;
                const correctCount = quizList.filter(q => {
                  const ans = selectedAnswers[q.id];
                  const letter = (q.correct_answer || '').trim().charAt(0).toUpperCase();
                  return ans && letter && ans.trim().toUpperCase().startsWith(letter);
                }).length;

                return (
                <div className="space-y-4 animate-fade-up">
                  <div className="flex flex-wrap justify-between items-center gap-2 p-3 rounded-xl bg-slate-900/80 border border-slate-800/90">
                    <div className="flex items-center gap-2.5 text-xs">
                      <span className="text-slate-300 font-medium">
                        {appLanguage === 'en' ? 'Questions Generated by Agent' : 'Agent द्वारा पूछे गए प्रश्न'}
                      </span>
                      {answeredCount > 0 && (
                        <span className="px-2.5 py-0.5 rounded-full bg-emerald-950/60 border border-emerald-700/60 text-emerald-300 font-semibold text-[11px]">
                          {appLanguage === 'en' ? `Score: ${correctCount}/${quizList.length}` : `स्कोर: ${correctCount}/${quizList.length}`}
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-2">
                      {answeredCount > 0 && (
                        <button
                          type="button"
                          onClick={() => setSelectedAnswers({})}
                          className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs font-medium transition"
                        >
                          {appLanguage === 'en' ? 'Reset' : 'रीसेट'}
                        </button>
                      )}
                      <button
                        onClick={handleRegenerateQuiz}
                        disabled={regeneratingQuiz || !sessionData.session_id}
                        className="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold disabled:opacity-50 shadow-sm shadow-indigo-600/30 transition"
                      >
                        {regeneratingQuiz ? (appLanguage === 'en' ? 'Generating...' : 'बना रहे हैं...') : (appLanguage === 'en' ? '🔄 New Questions' : '🔄 नए प्रश्न बनाएँ')}
                      </button>
                    </div>
                  </div>

                  {!sessionData.quiz && (
                    <div className="space-y-3 animate-pulse">
                      {[1, 2, 3].map(n => (
                        <div key={n} className="p-5 rounded-2xl bg-slate-900/80 border border-slate-800/90 space-y-3">
                          <div className="h-4 bg-slate-800 rounded w-3/4"></div>
                          <div className="grid grid-cols-2 gap-2.5">
                            <div className="h-9 bg-slate-800/70 rounded-xl"></div>
                            <div className="h-9 bg-slate-800/70 rounded-xl"></div>
                            <div className="h-9 bg-slate-800/70 rounded-xl"></div>
                            <div className="h-9 bg-slate-800/70 rounded-xl"></div>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}

                  {quizList.map((q, idx) => {
                    const userAns = selectedAnswers[q.id];
                    const answered = Boolean(userAns);
                    const correctLetter = (q.correct_answer || '').trim().charAt(0).toUpperCase();
                    const isCorrect = answered && Boolean(correctLetter) && userAns.trim().toUpperCase().startsWith(correctLetter);

                    return (
                      <div key={q.id || idx} className="p-4 sm:p-5 rounded-2xl bg-slate-900/80 border border-slate-800/90 shadow-lg text-xs">
                        <p className="font-semibold text-slate-100 text-sm mb-3.5 leading-snug">
                          {idx + 1}. {q.question}
                        </p>
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 mb-2">
                          {(Array.isArray(q.options) ? q.options : []).map((opt, oIdx) => {
                            const selected = userAns === opt;
                            const isThisCorrect = Boolean(correctLetter) && opt.trim().toUpperCase().startsWith(correctLetter);

                            let cls = 'p-3 rounded-xl border text-left bg-slate-950/90 border-slate-800 text-slate-300 hover:border-slate-600 hover:bg-slate-900 transition-all cursor-pointer';
                            if (answered) {
                              if (isThisCorrect) cls = 'p-3 rounded-xl border text-left bg-emerald-950/60 border-emerald-500/80 text-emerald-200 font-semibold transition-all';
                              else if (selected) cls = 'p-3 rounded-xl border text-left bg-rose-950/60 border-rose-500/80 text-rose-200 transition-all';
                              else cls = 'p-3 rounded-xl border text-left bg-slate-950/40 border-slate-800/60 text-slate-500 opacity-60 transition-all';
                            }

                            return (
                              <button
                                key={oIdx}
                                type="button"
                                onClick={() => setSelectedAnswers(prev => ({ ...prev, [q.id]: opt }))}
                                className={cls}
                              >
                                {opt}
                              </button>
                            );
                          })}
                        </div>
                        {answered && (
                          <div className="mt-3 p-3 rounded-xl bg-slate-950/90 border border-slate-800 text-[11px] text-slate-300 leading-relaxed animate-fade-up">
                            <strong>
                              {isCorrect
                                ? (appLanguage === 'en' ? '✅ Correct Answer!' : '✅ सही उत्तर!')
                                : (appLanguage === 'en' ? `❌ Incorrect! Correct: ${q.correct_answer}` : `❌ गलत! सही उत्तर: ${q.correct_answer}`)}
                            </strong>
                            <p className="mt-1 text-slate-400">{q.explanation}</p>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
                );
              })()}

              {/* Chat Tab */}
              {activeTab === 'chat' && (
                <div className="flex flex-col h-[580px] bg-slate-900/90 border border-slate-800/90 rounded-2xl overflow-hidden shadow-2xl animate-fade-up">
                  <div className="px-4 py-3 border-b border-slate-800/80 bg-slate-950/40 flex justify-between items-center text-xs">
                    <div className="flex items-center gap-2">
                      <span className="font-bold text-white">
                        {appLanguage === 'en' ? 'Ask Anything About Video' : 'वीडियो से जुड़ा कोई भी सवाल पूछें'}
                      </span>
                      {sessionData.rag_ready ? (
                        <span className="text-[10px] text-emerald-400 bg-emerald-950/70 px-2 py-0.5 rounded-full border border-emerald-800/70 flex items-center gap-1">
                          <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" /> RAG Ready
                        </span>
                      ) : (
                        <span className="text-[10px] text-amber-300 bg-amber-950/60 px-2 py-0.5 rounded-full border border-amber-700/60 flex items-center gap-1 animate-pulse">
                          <span className="w-1.5 h-1.5 rounded-full bg-amber-400" /> {appLanguage === 'en' ? 'Indexing RAG...' : 'RAG इंडेक्स जारी...'}
                        </span>
                      )}
                    </div>
                    {chatMessages.length > 0 && (
                      <button
                        type="button"
                        onClick={() => setChatMessages([])}
                        className="text-[11px] text-slate-400 hover:text-white px-2 py-0.5 rounded hover:bg-slate-800 transition"
                      >
                        {appLanguage === 'en' ? 'Clear' : 'साफ़ करें'}
                      </button>
                    )}
                  </div>

                  <div className="flex-1 overflow-y-auto p-4 space-y-3.5 flex flex-col">
                    {chatMessages.length === 0 && (
                      <div className="flex-1 flex flex-col items-center justify-center text-center p-6 text-slate-500 text-xs">
                        <div className="w-11 h-11 rounded-2xl bg-slate-950 border border-slate-800 flex items-center justify-center text-xl mb-3 shadow-inner">
                          💬
                        </div>
                        <p className="text-slate-300 font-semibold mb-1">
                          {appLanguage === 'en'
                            ? 'Ask anything about what was taught in this video'
                            : 'इस वीडियो में क्या सिखाया गया है, इसके बारे में कोई भी प्रश्न पूछें'}
                        </p>
                        <p className="text-[11px] text-slate-500 mb-4 max-w-sm">
                          {appLanguage === 'en'
                            ? 'Answers are strictly grounded in the video transcript with clickable timestamps.'
                            : 'सभी जवाब वीडियो ट्रांसक्रिप्ट के आधार पर सटीक टाइमस्टैम्प के साथ मिलेंगे।'}
                        </p>
                        <div className="flex flex-wrap justify-center gap-2 max-w-md">
                          {(appLanguage === 'en'
                            ? [
                                'Summarize the main topic',
                                'What key concepts or steps are taught?',
                                'What are the top takeaways?'
                              ]
                            : [
                                'वीडियो का मुख्य विषय संक्षेप में बताएं',
                                'इसमें कौन-से मुख्य कॉन्सेप्ट सिखाए गए?',
                                'सबसे ज़रूरी निष्कर्ष क्या हैं?'
                              ]
                          ).map((promptText, pIdx) => (
                            <button
                              key={pIdx}
                              type="button"
                              onClick={() => handleSendMessage(promptText)}
                              className="px-3 py-1.5 rounded-full bg-slate-950 hover:bg-slate-800 border border-slate-800 hover:border-red-500/40 text-[11px] text-slate-300 hover:text-white transition cursor-pointer"
                            >
                              {promptText}
                            </button>
                          ))}
                        </div>
                      </div>
                    )}
                    {chatMessages.map((m, i) => (
                      <div key={i} className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}>
                        <div className={`max-w-[85%] px-3.5 py-2.5 rounded-2xl text-xs leading-relaxed shadow-sm ${
                          m.role === 'user'
                            ? 'bg-gradient-to-br from-red-600 to-rose-600 text-white rounded-tr-sm chat-user-markdown'
                            : 'bg-slate-950/90 border border-slate-800 text-slate-200 rounded-tl-sm'
                        }`}>
                          <MarkdownRenderer content={m.content} />
                          {Array.isArray(m.citations) && m.citations.length > 0 && (
                            <div className="mt-2 pt-2 border-t border-slate-800/80 flex flex-wrap items-center gap-1.5">
                              <span className="text-[10px] text-slate-500 mr-0.5">
                                {appLanguage === 'en' ? 'Jump:' : 'यहाँ देखें:'}
                              </span>
                              {m.citations.map((c, ci) => {
                                const seekSec = typeof c.start === 'number'
                                  ? Math.floor(c.start)
                                  : (() => {
                                      const parts = String(c.timestamp || '0:00').split(':').map(Number);
                                      if (parts.length === 3) return (parts[0] * 3600) + (parts[1] * 60) + parts[2];
                                      if (parts.length === 2) return (parts[0] * 60) + parts[1];
                                      return 0;
                                    })();
                                return (
                                  <button
                                    key={ci}
                                    type="button"
                                    onClick={() => setVideoSeek(prev => ({ start: seekSec, autoplay: 1, key: prev.key + 1 }))}
                                    title={appLanguage === 'en' ? `Jump video to ${c.timestamp}` : `वीडियो में ${c.timestamp} पर जाएं`}
                                    className="px-2 py-0.5 rounded-md bg-slate-900 hover:bg-red-950/70 hover:border-red-600/70 hover:text-red-300 text-[10px] text-slate-300 border border-slate-700/80 transition cursor-pointer"
                                  >
                                    ⏱ {c.timestamp}
                                  </button>
                                );
                              })}
                            </div>
                          )}
                        </div>
                      </div>
                    ))}
                    {chatLoading && (
                      <div className="px-3.5 py-2.5 bg-slate-950 border border-slate-800 rounded-2xl rounded-tl-sm text-xs text-slate-400 w-fit flex items-center gap-2">
                        <span className="flex gap-1">
                          <span className="w-1.5 h-1.5 rounded-full bg-red-400 animate-bounce" style={{ animationDelay: '0ms' }} />
                          <span className="w-1.5 h-1.5 rounded-full bg-red-400 animate-bounce" style={{ animationDelay: '150ms' }} />
                          <span className="w-1.5 h-1.5 rounded-full bg-red-400 animate-bounce" style={{ animationDelay: '300ms' }} />
                        </span>
                        <span>{appLanguage === 'en' ? 'Searching transcript...' : 'वीडियो में खोज रहे हैं...'}</span>
                      </div>
                    )}
                    <div ref={chatEndRef} />
                  </div>

                  <div className="p-2.5 border-t border-slate-800/80 flex gap-2 bg-slate-950/80">
                    <input
                      type="text"
                      placeholder={appLanguage === 'en' ? "Ask anything about what was said or taught in this video..." : "वीडियो के बारे में कोई भी प्रश्न पूछें..."}
                      value={inputQuery}
                      onChange={(e) => setInputQuery(e.target.value)}
                      onKeyDown={(e) => e.key === 'Enter' && handleSendMessage()}
                      className="flex-1 px-3.5 py-2.5 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-red-500/70"
                    />
                    <button
                      onClick={() => handleSendMessage()}
                      disabled={chatLoading || !inputQuery.trim()}
                      className="px-4 py-2.5 rounded-xl bg-gradient-to-r from-red-600 to-rose-600 hover:from-red-500 hover:to-rose-500 text-white text-xs font-semibold shadow-md shadow-red-600/20 disabled:opacity-50 transition"
                    >
                      {appLanguage === 'en' ? 'Send' : 'भेजें'}
                    </button>
                  </div>
                </div>
              )}

            </div>
          </div>
        )}

      </main>
    </div>
  );
}
