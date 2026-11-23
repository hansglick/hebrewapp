// La fenêtre « Vérification » (cf. demande explicite du user, app.revision_agent.checks), à droite, dans les tâches
// complétion, expression libre, mot et question : la leçon en cours (choisie), la leçon de la phrase attendue de
// l'exercice, puis, en puces, chacun des concepts que le cours lui rattache, avec la leçon où il est introduit (grisé
// s'il vient après la leçon choisie).
// Discrète : une simple aide à la vérification.
export default function Verification({ check }) {
  return (
    <div className="ra-check">
      <p className="ra-check-line">
        Leçon en cours : <strong>{check.current}</strong>
      </p>
      <p className="ra-check-line">
        Phrase : leçon <strong>{check.lesson}</strong>
      </p>
      {check.concepts.length > 0 ? (
        <ul className="ra-check-list">
          {check.concepts.map((concept) => (
            <li key={concept.id} className={concept.seen ? "" : "ra-check-unseen"}>
              <strong>{concept.id}</strong> · {concept.label}
              {!concept.seen && " (pas encore vu)"}
            </li>
          ))}
        </ul>
      ) : (
        <p className="ra-check-line">Aucun concept</p>
      )}
    </div>
  );
}
