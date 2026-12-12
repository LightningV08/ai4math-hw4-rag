namespace OctcRag

/-- Все целевые карточки, которые уже нашлись, остаются в выдаче. -/
def Keeps (need before after : List String) : Prop :=
  ∀ x, x ∈ need → x ∈ before → x ∈ after

/-- Если третья карточка исчезла, потери нет ровно тогда, когда она не нужна. -/
theorem keeps_iff (need : List String) (a b c d : String)
    (gone : c ∉ [a, d, b]) :
    Keeps need [a, b, c] [a, d, b] ↔ c ∉ need := by
  constructor
  · intro keep hc
    exact gone (keep c hc (by simp))
  · intro unused x needed found
    simp at found
    rcases found with rfl | rfl | rfl
    · simp
    · simp
    · exact False.elim (unused needed)

-- C2. Карточка о симметрии уходит, формула остаётся, появляется пустая функция.
example : Keeps ["C-power", "C-empty"]
    ["C-power", "E-mod", "E-sym"] ["C-power", "C-empty", "E-mod"] := by
  rw [keeps_iff _ _ _ _ _ (by simp)]
  simp

-- X8. Единственная найденная целевая карточка о лексикографическом порядке исчезает.
example : ¬ Keeps ["P-lex", "P-linear"]
    ["C-exp", "E-mod", "P-lex"] ["C-exp", "F-map", "E-mod"] := by
  rw [keeps_iff _ _ _ _ _ (by simp)]
  simp

end OctcRag
