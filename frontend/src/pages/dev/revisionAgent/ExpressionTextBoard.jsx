import { useState } from "react";
import Followup from "./Followup";
import Verification from "./Verification";
import { Course } from "./Program";
import { HintDot, StreamedSentence } from "./QuestionBoard";
import TaskLayout from "./TaskLayout";
import TeacherSpeech from "./TeacherSpeech";

const INSTRUCTION = "Réponds à la question par une phrase complète.";
const EXERCISE_NAMES = { expression: "Expression libre" };

// Tâche « Expression libre », page texte (cf. demande explicite du user), dans le gabarit de la tâche « Question » (cf.
// QuestionBoard) : conversation avec le prof ; un tableau « Expression libre », fixe dès la première question, où
// s'écrit chaque question, dite par l'application, avec, à gauche, la pastille de l'indice (un seul, tiré au hasard :
// un verbe ou un mot en hébreu, ou l'aide d'un concept en français) et, en haut à droite, le bouton « ? », qui
// déroule sous la question le cours de chacun de ses sujets (concept, conjugaison, préposition déclinée) ; le tableau
// s'efface au passage à la question suivante. La réponse de l'élève et son évaluation s'affichent dans la fenêtre de
// la réponse (cf. StudentAnswer, composer). À droite : le suivi, puis « Question suivante » accolée à « Arrêter la
// séance ».
export default function ExpressionTextBoard({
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
  // Dernière question posée : elle reste au tableau, effacée, entre deux questions.
  const [lastExercise, setLastExercise] = useState(null);
  if (exercise && exercise !== lastExercise) setLastExercise(exercise);
  // Le cours déroulé par « ? », pour la question où il a été ouvert seulement : il se referme à la suivante.
  const [helpFor, setHelpFor] = useState(null);

  if (!teacher && !notice && !clock) return null;

  const speech = (notice || teacher) && (
    <>
      {notice && <p className="ra-alert">{notice}</p>}
      {teacher && <TeacherSpeech key={teacher.id} line={teacher} />}
    </>
  );

  // Le tableau s'efface au passage à la question suivante (closing), comme la réponse de l'élève (cf. .ra-slate).
  const shown = exercise ?? lastExercise;
  const erased = !done && (closing || !exercise);
  const helpOpen = Boolean(shown) && helpFor === shown.number && !erased;
  const courses = shown?.courses ?? [];
  const board = (shown || done) && (
    <div key={done ? "done" : `question-${shown.number}`} className={`ra-slate ${erased ? "ra-slate-erased" : ""}`}>
      {done ? (
        <p className="ra-done">Toutes les questions ont été posées.</p>
      ) : (
        <>
          <div className="ra-expression-head">
            <p className="ra-declension-instruction">{INSTRUCTION}</p>
            {courses.length > 0 && (
              <button
                type="button"
                className={`ra-help-button ${helpOpen ? "ra-help-button-open" : ""}`}
                onClick={() => setHelpFor(helpOpen ? null : shown.number)}
                aria-expanded={helpOpen}
                aria-label={helpOpen ? "Refermer le rappel du cours" : "Rappel du cours"}
                title="Rappel du cours"
              >
                ?
              </button>
            )}
          </div>
          <StreamedSentence
            sentence={shown.question}
            spans={[]}
            dot={hint?.offered && !hint.text && !erased && <HintDot key={shown.number} onClick={onHint} />}
          />
          {hint?.text && !erased && (
            <p className="ra-question-hint">
              Indice :{" "}
              {hint.hebrew ? (
                <strong dir="rtl" lang="he">
                  {hint.text}
                </strong>
              ) : (
                <strong>{hint.text}</strong>
              )}
            </p>
          )}
          {/* Le cours de chaque sujet de la réponse type : même volet que le programme (cf. Program). */}
          <div className={`ra-fold ra-course-fold ${helpOpen ? "" : "ra-fold-closed"}`}>
            <div className="ra-fold-inner">
              {courses.map((course, i) => (
                <blockquote key={i} className="ra-course-text ra-expression-course">
                  <p className="ra-expression-course-title">{course.label}</p>
                  <Course topic={course} />
                </blockquote>
              ))}
            </div>
          </div>
        </>
      )}
    </div>
  );

  // « Question suivante » : après une évaluation, ou pour passer la question.
  const canGoOn = !done && !closing && Boolean(exercise);
  const controls = clock && (
    <>
      <button type="button" className="ra-next ra-next-side" onClick={onNext} disabled={!canGoOn}>
        Question suivante
      </button>
      {clock}
    </>
  );

  return (
    <TaskLayout
      // La réponse enregistrée de l'élève, avec son évaluation (cf. StudentAnswer), et les fenêtres qui restent à la
      // fin de la séance, jusqu'à la fin de la connexion (keepOnDone).
      composer={composer && composer(null)}
      conversation={speech || null}
      exercise={board || null}
      exerciseKey="board"
      exerciseLabel="Expression libre"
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
