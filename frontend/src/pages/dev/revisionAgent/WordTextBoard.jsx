import { useState } from "react";
import Followup from "./Followup";
import Verification from "./Verification";
import { Course } from "./Program";
import { HintDot } from "./QuestionBoard";
import TaskLayout from "./TaskLayout";
import TeacherSpeech from "./TeacherSpeech";

const INSTRUCTION = "Construis une phrase qui respecte ces contraintes :";
const EXERCISE_NAMES = { mot: "Mot" };

// Tâche « Mot », page texte (cf. demande explicite du user), dans le gabarit de l'expression libre (cf.
// ExpressionTextBoard) : conversation avec le prof ; un tableau « Mot », fixe dès la première phrase, où s'écrivent les
// contraintes, en liste calée à gauche (un verbe, un mot, une préposition, sous leur forme libre ou exacte, un
// concept, un temps), avec, à gauche de la consigne, la pastille de l'indice (la traduction française de la phrase du
// cours) et, à côté d'un concept, la pastille « ? », qui déroule sa fiche. Phrase réussie : la phrase du cours s'écrit
// sous les contraintes. Le tableau s'efface au passage à la phrase suivante. La phrase de l'élève et son évaluation
// s'affichent dans la fenêtre de la réponse (cf. StudentAnswer, composer). À droite : le suivi, puis « Phrase
// suivante » accolée à « Arrêter la séance ».
export default function WordTextBoard({
  teacher,
  exercise,
  hint,
  closing,
  score,
  done,
  notice,
  onHint,
  onNext,
  clock,
  composer,
  keepOnDone = false,
}) {
  // Dernières contraintes affichées : elles restent au tableau, effacées, entre deux phrases.
  const [lastExercise, setLastExercise] = useState(null);
  if (exercise && exercise !== lastExercise) setLastExercise(exercise);
  // La fiche déroulée par « ? » : {number, index}, pour la phrase où elle a été ouverte seulement.
  const [helpFor, setHelpFor] = useState(null);

  if (!teacher && !notice && !clock) return null;

  const speech = (notice || teacher) && (
    <>
      {notice && <p className="ra-alert">{notice}</p>}
      {teacher && <TeacherSpeech key={teacher.id} line={teacher} />}
    </>
  );

  const shown = exercise ?? lastExercise;
  const erased = !done && (closing || !exercise);
  const isOpen = (i) => Boolean(shown) && !erased && helpFor?.number === shown.number && helpFor.index === i;
  const board = (shown || done) && (
    <div key={done ? "done" : `sentence-${shown.number}`} className={`ra-slate ${erased ? "ra-slate-erased" : ""}`}>
      {done ? (
        <p className="ra-done">Toutes les phrases ont été construites.</p>
      ) : (
        <>
          <div className="ra-word-head">
            {hint?.offered && !hint.text && !erased && <HintDot key={shown.number} onClick={onHint} />}
            <p className="ra-declension-instruction">{INSTRUCTION}</p>
          </div>
          <ul className="ra-word-constraints" dir="ltr">
            {shown.constraints.map((constraint, i) => (
              <li key={i}>
                <div className="ra-word-constraint">
                  <span className="ra-word-constraint-name">{constraint.name} :</span>
                  {constraint.value ? (
                    <bdi className="ra-word-constraint-value" lang="he">
                      {constraint.value}
                    </bdi>
                  ) : (
                    <span className="ra-word-constraint-text">{constraint.text}</span>
                  )}
                  {constraint.note && <span className="ra-word-constraint-note">({constraint.note})</span>}
                  {constraint.course && (
                    <button
                      type="button"
                      className={`ra-help-button ${isOpen(i) ? "ra-help-button-open" : ""}`}
                      onClick={() => setHelpFor(isOpen(i) ? null : { number: shown.number, index: i })}
                      aria-expanded={isOpen(i)}
                      aria-label={isOpen(i) ? "Refermer la fiche du concept" : "Fiche du concept"}
                      title="Fiche du concept"
                    >
                      ?
                    </button>
                  )}
                </div>
                {/* La fiche du concept : même volet que le programme (cf. Program). */}
                {constraint.course && (
                  <div className={`ra-fold ra-course-fold ${isOpen(i) ? "" : "ra-fold-closed"}`}>
                    <div className="ra-fold-inner">
                      <blockquote className="ra-course-text ra-expression-course">
                        <p className="ra-expression-course-title">{constraint.course.label}</p>
                        <Course topic={constraint.course} />
                      </blockquote>
                    </div>
                  </div>
                )}
              </li>
            ))}
          </ul>
          {hint?.text && !erased && (
            <p className="ra-question-hint">
              Indice : <strong>{hint.text}</strong>
            </p>
          )}
          {shown.example && (
            <div className="ra-word-example">
              <p className="ra-declension-instruction">Phrase du cours :</p>
              <p className="ra-word-example-he" dir="rtl" lang="he">
                {shown.example.he}
              </p>
              {shown.example.fr && <p className="ra-word-example-fr">{shown.example.fr}</p>}
            </div>
          )}
        </>
      )}
    </div>
  );

  // « Phrase suivante » : après une évaluation, ou pour passer la phrase.
  const canGoOn = !done && !closing && Boolean(exercise);
  const controls = clock && (
    <>
      <button type="button" className="ra-next ra-next-side" onClick={onNext} disabled={!canGoOn}>
        Phrase suivante
      </button>
      {clock}
    </>
  );

  return (
    <TaskLayout
      // La phrase enregistrée de l'élève, avec son évaluation (cf. StudentAnswer), et les fenêtres qui restent à la fin
      // de la séance, jusqu'à la fin de la connexion (keepOnDone).
      composer={composer && composer(null)}
      conversation={speech || null}
      exercise={board || null}
      exerciseKey="board"
      exerciseLabel="Mot"
      exercisePersistent
      closing={closing}
      clock={controls || null}
      check={shown?.check && !done ? <Verification check={shown.check} /> : null}
      followup={<Followup history={score?.history ?? []} names={EXERCISE_NAMES} />}
      followupLabel="Suivi"
      compactSide
      finished={done && !keepOnDone}
    />
  );
}
