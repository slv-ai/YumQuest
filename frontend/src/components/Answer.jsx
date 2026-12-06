
import ReactMarkdown from 'react-markdown'

// Displays the generated answer, retrieved recipes,
// usage details, and feedback buttons.

export default function Answer({ result, rating, onRate }) {

  const {
    id,
    answer,
    sources = [],
    model,
    prompt_tokens,
    completion_tokens,
    cost,
    seconds
  } = result

  return (
    <section className="card" aria-live="polite">

      {/* Generated answer */}
      <div className="answer">
        <ReactMarkdown>{answer || ''}</ReactMarkdown>
      </div>

      {/* Retrieved recipe sources */}
      {sources.length > 0 && (
        <>
          <h2>Matching recipes</h2>

          <ul className="sources">
            {sources.map((s) => (
              <li key={s.id}>
                {s.title}
              </li>
            ))}
          </ul>
        </>
      )}

      {/* Usage information */}
      <p className="meta">
        {model || 'Unknown model'}
        {' · '}
        {prompt_tokens ?? 0}+{completion_tokens ?? 0} tokens
        {' · '}
        {cost == null ? 'cost unknown' : `$${Number(cost).toFixed(5)}`}
        {' · '}
        {seconds == null ? 'N/A' : `${Number(seconds).toFixed(1)}s`}
      </p>

      {/* User feedback */}
      {id && (
        <div className="rating">
          <span>Was this helpful?</span>

          <button
            type="button"
            aria-label="Helpful"
            aria-pressed={rating === 1}
            onClick={() => onRate(1)}
          >
            👍
          </button>

          <button
            type="button"
            aria-label="Not helpful"
            aria-pressed={rating === -1}
            onClick={() => onRate(-1)}
          >
            👎
          </button>
        </div>
      )}

    </section>
  )
}
