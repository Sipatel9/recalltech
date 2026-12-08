import { useEffect, useRef, useState } from 'react'
import './VoiceAssistantPremium.css'
import './VoiceInvoice.css'

import './RecallTechVoiceRefinement.css'

const SUGGESTED_QUESTIONS = [
  {
    label: 'Find a device',
    question: 'Where is my iPhone 16 Pro?',
    icon: '⌖'
  },
  {
    label: 'Check stock',
    question: 'How many devices are in stock?',
    icon: '▦'
  },
  {
    label: 'Sales history',
    question: 'Who bought my Samsung Galaxy S23?',
    icon: '↗'
  },
  {
    label: 'Sales revenue',
    question: 'How much revenue have I made?',
    icon: '£'
  }
]

// App.jsx may continue passing devices={devices}; this screen now asks
// the existing FastAPI /siri/ask endpoint instead of filtering React data.
export default function VoiceAssistant({ recordType = 'test' }) {
  const [question, setQuestion] = useState('')
  const [messages, setMessages] = useState([])
  const [waiting, setWaiting] = useState(false)
  const [listening, setListening] = useState(false)
  const [readReplies, setReadReplies] = useState(true)
  const [error, setError] = useState('')

  const recognitionRef = useRef(null)
  const requestRef = useRef(null)
  const submittingRef = useRef(false)
  const messageIdRef = useRef(0)
  const endRef = useRef(null)
  const pendingInvoiceRef = useRef(null)
  const previousQuestionRef = useRef(null)
  const lastModeRef = useRef(recordType)
  const [invoiceDecisions, setInvoiceDecisions] = useState({})

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [messages, waiting])

  useEffect(() => {
    return () => {
      requestRef.current?.abort()
      recognitionRef.current?.abort()
      if ('speechSynthesis' in window) window.speechSynthesis.cancel()
    }
  }, [])

  // Clear all invoice approvals and chat context on mode change.
  useEffect(() => {
    if (lastModeRef.current !== recordType) {
      requestRef.current?.abort()
      pendingInvoiceRef.current = null
      previousQuestionRef.current = null
      lastModeRef.current = recordType
      setInvoiceDecisions({})
      setMessages([])
    }
  }, [recordType])

  function newMessage(role, text, extra = {}) {
    messageIdRef.current += 1
    return { id: messageIdRef.current, role, text, ...extra }
  }

  function speak(text) {
    if (!('speechSynthesis' in window)) return
    window.speechSynthesis.cancel()

    const utterance = new SpeechSynthesisUtterance(text)
    utterance.lang = 'en-GB'
    utterance.rate = 0.95
    window.speechSynthesis.speak(utterance)
  }

  function chooseInvoice(invoice) {
    if (submittingRef.current) return
    const deviceNames = invoice.devices.map(d => [d.brand, d.model].filter(Boolean).join(' ')).join(', ')
    const message = newMessage(
      'assistant',
      `Please confirm ${invoice.record_type === 'real' ? 'issued Real invoice' : 'demo Sale'} #${invoice.sale_id}: ${deviceNames}, buyer ${invoice.buyer}, total £${Number(invoice.total_amount).toFixed(2)}.`,
      { invoice_action: 'confirm', invoice }
    )
    pendingInvoiceRef.current = { invoice, messageId: message.id }
    setMessages(previous => [...previous, message])
    if (readReplies) speak(message.text)
  }

  function confirmInvoice(invoice, messageId) {
    if (invoice.record_type !== recordType || !['test', 'real'].includes(invoice.record_type)) return
    setInvoiceDecisions(previous => ({ ...previous, [messageId]: 'confirmed' }))
    if (pendingInvoiceRef.current?.messageId === messageId) pendingInvoiceRef.current = null
    const reply = newMessage(
      'assistant',
      invoice.record_type === 'real'
        ? `Confirmed: existing issued invoice ${invoice.invoice_number} for Real Sale #${invoice.sale_id}. Download the PDF below. No new invoice was issued and no sale or stock was changed.`
        : `Confirmed: demo Sale #${invoice.sale_id}. Use the download link below to save the sample invoice PDF. No sale or stock was changed.`,
      { download_invoice: invoice }
    )
    setMessages(previous => [...previous, reply])
    if (readReplies) speak(reply.text)
  }

  function cancelInvoice(messageId) {
    setInvoiceDecisions(previous => ({ ...previous, [messageId]: 'cancelled' }))
    if (pendingInvoiceRef.current?.messageId === messageId) pendingInvoiceRef.current = null
    const reply = newMessage('assistant', 'Invoice request cancelled. No sale or stock was changed.')
    setMessages(previous => [...previous, reply])
    if (readReplies) speak(reply.text)
  }

  async function askRecallTech(text) {
    // Never reuse a previous question across Demo/Real mode changes.
    if (lastModeRef.current !== recordType) {
      previousQuestionRef.current = null
      lastModeRef.current = recordType
    }
    const prompt = String(text ?? '').trim()
    if (!prompt || submittingRef.current) return

    // Spoken or typed confirmation: show a download link rather than
    // starting a download automatically (browsers may block voice-triggered downloads).
    const simpleReply = prompt.toLowerCase().replace(/[.!?]+$/g, '').trim()
    const pending = pendingInvoiceRef.current
    if (pending && /^(yes|yeah|yep|confirm|go ahead|okay|ok|sure|please do)$/.test(simpleReply)) {
      setQuestion('')
      setMessages(previous => [...previous, newMessage('user', prompt)])
      confirmInvoice(pending.invoice, pending.messageId)
      return
    }
    if (pending && /^(no|nope|cancel|stop|never mind|nevermind)$/.test(simpleReply)) {
      setQuestion('')
      setMessages(previous => [...previous, newMessage('user', prompt)])
      cancelInvoice(pending.messageId)
      return
    }
    if (pending) {
      setInvoiceDecisions(previous => ({ ...previous, [pending.messageId]: 'expired' }))
      pendingInvoiceRef.current = null
    }

    submittingRef.current = true
    setWaiting(true)
    setError('')
    setQuestion('')
    const userMessage = newMessage('user', prompt)
    setMessages(previous => [...previous, userMessage])

    const controller = new AbortController()
    requestRef.current = controller

    try {
      const response = await fetch('/api/siri/ask', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
        question: prompt,
        record_type: recordType,
        previous_question: previousQuestionRef.current
    }),
        signal: controller.signal
      })

      const data = await response.json().catch(() => ({}))
      // Ignore a response belonging to the mode that was just left.
      if (recordType !== lastModeRef.current) return

      if (!response.ok) {
        const detail = typeof data.detail === 'string' ? data.detail : ''
        throw new Error(detail || `RecallTech couldn't answer (HTTP ${response.status}).`)
      }

      if (typeof data.answer !== 'string' || !data.answer.trim()) {
        throw new Error('The assistant returned an empty answer.')
      }

      const answer = data.answer.trim()
      const assistantMessage = newMessage('assistant', answer, {
        invoice_action: data.invoice_action || null,
        invoice: data.invoice || null,
        invoices: Array.isArray(data.invoices) ? data.invoices : [],
        // Assistant Brain: a direct download link (invoice found or just issued).
        download_invoice: data.download_invoice && data.download_invoice.record_type === recordType
          ? data.download_invoice
          : null
      })
      if (data.invoice_action === 'confirm' && data.invoice) {
        pendingInvoiceRef.current = { invoice: data.invoice, messageId: assistantMessage.id }
      }
      setMessages(previous => [...previous, assistantMessage])
      // V9: remember the resolved question ("who bought samsung s24"), so the
      // next follow-up ("where is it?") still knows which device we mean.
      previousQuestionRef.current =
        typeof data.resolved_question === 'string' && data.resolved_question.trim()
          ? data.resolved_question.trim()
          : prompt

      if (readReplies) speak(answer)
    } catch (err) {
      if (err.name !== 'AbortError') {
        setError(
          `${err.message || 'Could not connect to RecallTech.'} ` +
          'Check that the FastAPI backend is running, then try again.'
        )
        setQuestion(prompt)
      }
    } finally {
      submittingRef.current = false
      requestRef.current = null
      setWaiting(false)
    }
  }

  function startListening() {
    setError('')

    const SpeechRecognition =
      window.SpeechRecognition || window.webkitSpeechRecognition

    if (!SpeechRecognition) {
      setError('This browser does not support speech recognition. You can type your question instead.')
      return
    }

    if (submittingRef.current || listening) return

    const recognition = new SpeechRecognition()
    recognition.lang = 'en-GB'
    recognition.interimResults = false
    recognition.maxAlternatives = 1
    recognitionRef.current = recognition

    recognition.onresult = event => {
      const spoken = event.results?.[0]?.[0]?.transcript?.trim()
      if (spoken) {
        setQuestion(spoken)
        void askRecallTech(spoken)
      }
    }

    recognition.onerror = event => {
      if (event.error !== 'aborted') {
        setError(`Microphone error: ${event.error}. You can still type a question.`)
      }
      setListening(false)
    }

    recognition.onend = () => {
      setListening(false)
      recognitionRef.current = null
    }

    try {
      recognition.start()
      setListening(true)
    } catch (err) {
      setListening(false)
      setError(err.message || 'Could not start the microphone.')
    }
  }

  function stopListening() {
    recognitionRef.current?.abort()
    setListening(false)
  }

  function clearChat() {
    if (submittingRef.current) return
    setMessages([])
    previousQuestionRef.current = null
    setInvoiceDecisions({})
    pendingInvoiceRef.current = null
    setError('')
    setQuestion('')
    if ('speechSynthesis' in window) window.speechSynthesis.cancel()
  }

  return (
    <section className="rt-ai" aria-label="RecallTech Assistant">
      <div className="rt-ai__hero">
        <div className="rt-ai__hero-content">
          <span className="rt-ai__eyebrow"><span className="rt-ai__dot" /> RECALLTECH ASSISTANT</span>
          <h2>Ask your business.<br /><span>Get the answer.</span></h2>
          <p>Find devices, check stock, look up buyers and review recorded sales — simply ask RecallTech.</p>
          <div className="rt-ai__hero-chips">
            <span>◈ Inventory</span><span>↗ Sales history</span><span>⌖ Locations</span>
          </div>
        </div>
        <div className="rt-ai__hero-art" aria-hidden="true">
          <div className="rt-ai__orb"><span>✦</span></div>
          <div className="rt-ai__orbit rt-ai__orbit--one" />
          <div className="rt-ai__orbit rt-ai__orbit--two" />
        </div>
      </div>

      <div className="rt-ai__layout">
        <div className="rt-ai__chat">
          <div className="rt-ai__chat-header">
            <div className="rt-ai__assistant-avatar" aria-hidden="true">R</div>
            <div>
              <h3>RecallTech Assistant</h3>
              <p>Answers based on your recorded business data</p>
            </div>
            <button type="button" className="rt-ai__clear" onClick={clearChat} disabled={waiting || messages.length === 0}>
              Clear chat
            </button>
          </div>

          <div className="rt-ai__conversation" aria-live="polite" aria-relevant="additions">
            {messages.length === 0 && (
              <div className="rt-ai__empty">
                <div className="rt-ai__welcome-icon" aria-hidden="true">✦</div>
                <h3>How can I help today?</h3>
                <p>Ask a question about your inventory, past sales, buyers or storage locations. I'll look it up in RecallTech.</p>
                <span>Try a question on the right or type your own below.</span>
              </div>
            )}

            {messages.map(message => (
              <div key={message.id} className={`rt-ai__message rt-ai__message--${message.role}`}>
                {message.role === 'assistant' && (
                  <span className="rt-ai__message-avatar" aria-hidden="true">R</span>
                )}
                <div className="rt-ai__bubble">
                  <p>{message.text}</p>
                  {message.invoice_action === 'choices' && message.invoices?.length > 0 && (
                    <div className="rt-invoice-choices">
                      {message.invoices.map(invoice => (
                        <button
                          type="button"
                          key={invoice.sale_id}
                          className="rt-invoice-choice"
                          onClick={() => chooseInvoice(invoice)}
                          disabled={waiting || invoice.record_type !== recordType}
                        >
                          <strong>{invoice.record_type === 'real' ? `Issued invoice ${invoice.invoice_number}` : `Demo Sale #${invoice.sale_id}`}</strong>
                          <span>{invoice.devices.map(d => [d.brand, d.model].filter(Boolean).join(' ')).join(', ')}</span>
                          <small>{invoice.buyer} · £{Number(invoice.total_amount).toFixed(2)}</small>
                        </button>
                      ))}
                    </div>
                  )}
                  {message.invoice_action === 'confirm' && message.invoice && !invoiceDecisions[message.id] && (
                    <div className="rt-invoice-confirm" aria-label="Confirm invoice details">
                      <div className="rt-invoice-confirm__label">{message.invoice.record_type === 'real' ? 'ISSUED REAL INVOICE' : 'DEMO INVOICE PREVIEW'}</div>
                      <div><span>Sale</span><strong>#{message.invoice.sale_id}</strong></div>
                      <div><span>Buyer</span><strong>{message.invoice.buyer}</strong></div>
                      <div><span>Devices</span><strong>{message.invoice.devices.map(d => [d.brand, d.model].filter(Boolean).join(' ')).join(', ')}</strong></div>
                      <div><span>Total</span><strong>£{Number(message.invoice.total_amount).toFixed(2)}</strong></div>
                      <small>{message.invoice.record_type === 'real' ? 'Downloads an already-issued invoice only. Does not create a new invoice.' : 'Sample only — not a real invoice.'}</small>
                      <div className="rt-invoice-confirm__actions">
                        <button type="button" onClick={() => confirmInvoice(message.invoice, message.id)} disabled={waiting || message.invoice.record_type !== recordType}>Confirm details</button>
                        <button type="button" onClick={() => cancelInvoice(message.id)} disabled={waiting}>Cancel</button>
                      </div>
                    </div>
                  )}
                  {message.download_invoice && message.download_invoice.record_type === recordType && (
                    <a
                      className="rt-invoice-download"
                      href={message.download_invoice.record_type === 'real'
                        ? `/api/invoices/real-sales/${message.download_invoice.sale_id}/pdf`
                        : `/api/invoices/sales/${message.download_invoice.sale_id}/pdf`}
                      download={message.download_invoice.record_type === 'real'
                        ? `${message.download_invoice.invoice_number}.pdf`
                        : `RecallTech-DEMO-${String(message.download_invoice.sale_id).padStart(5, '0')}.pdf`}
                    >
                      {message.download_invoice.record_type === 'real' ? '↓ Download issued PDF invoice' : '↓ Download sample PDF invoice'}
                    </a>
                  )}
                  {message.role === 'assistant' && (
                    <button type="button" className="rt-ai__replay" onClick={() => speak(message.text)}>
                      <span aria-hidden="true">♪</span> Read aloud
                    </button>
                  )}
                </div>
              </div>
            ))}

            {waiting && (
              <div className="rt-ai__message rt-ai__message--assistant">
                <span className="rt-ai__message-avatar" aria-hidden="true">R</span>
                <div className="rt-ai__bubble rt-ai__typing" role="status">
                  <span /><span /><span /> <small>Checking RecallTech records…</small>
                </div>
              </div>
            )}
            <div ref={endRef} />
          </div>

          {error && <p className="rt-ai__error" role="alert">{error}</p>}

          <form
            className="rt-ai__composer"
            onSubmit={event => {
              event.preventDefault()
              void askRecallTech(question)
            }}
          >
            <label htmlFor="rt-ai-question" className="rt-ai__sr-only">Ask RecallTech</label>
            <input
              id="rt-ai-question"
              type="text"
              maxLength={300}
              placeholder="Ask about a phone, buyer, sale or location…"
              value={question}
              onChange={event => setQuestion(event.target.value)}
              disabled={waiting}
              autoComplete="off"
            />
            <button
              type="button"
              className={`rt-ai__mic ${listening ? 'rt-ai__mic--active' : ''}`}
              onClick={listening ? stopListening : startListening}
              disabled={waiting}
              aria-label={listening ? 'Stop listening' : 'Ask by voice'}
              title={listening ? 'Stop listening' : 'Ask by voice'}
            >
              {listening ? '■' : '🎙'}
            </button>
            <button type="submit" className="rt-ai__send" disabled={waiting || !question.trim()}>
              {waiting ? '…' : '➤'}
              <span className="rt-ai__sr-only">Send question</span>
            </button>
          </form>

          <div className="rt-ai__footer">
            <label className="rt-ai__speech-toggle">
              <input
                type="checkbox"
                checked={readReplies}
                onChange={event => setReadReplies(event.target.checked)}
              />
              <span>Read replies aloud</span>
            </label>
            <span>Answers reflect saved records. Check details before acting.</span>
          </div>
        </div>

        <aside className="rt-ai__sidebar" aria-label="Suggested questions">
          <div className="rt-ai__side-heading">
            <span className="rt-ai__side-icon" aria-hidden="true">✧</span>
            <div><h3>Quick questions</h3><p>Tap to ask instantly</p></div>
          </div>
          <div className="rt-ai__suggestions">
            {SUGGESTED_QUESTIONS.map(suggestion => (
              <button
                type="button"
                key={suggestion.label}
                className="rt-ai__suggestion"
                onClick={() => void askRecallTech(suggestion.question)}
                disabled={waiting}
              >
                <span className="rt-ai__suggestion-icon" aria-hidden="true">{suggestion.icon}</span>
                <span className="rt-ai__suggestion-text"><strong>{suggestion.label}</strong><small>{suggestion.question}</small></span>
                <span className="rt-ai__suggestion-arrow" aria-hidden="true">↗</span>
              </button>
            ))}
          </div>
          <div className="rt-ai__note">
            <span aria-hidden="true">ⓘ</span>
            <p><strong>Answers from RecallTech records.</strong> Monthly finance answers and sample PDF invoice requests are available. Already-issued Real invoice PDFs can be downloaded after confirmation. Issuing a new Real invoice remains in Real Sales History.</p>
          </div>
        </aside>
      </div>
    </section>
  )
}
