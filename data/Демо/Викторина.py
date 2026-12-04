import json
import random
import sys
import tkinter as tk
from pathlib import Path

if getattr(sys, "frozen", False):
    FOLDER = Path(sys.executable).resolve().parent
else:
    FOLDER = Path(__file__).resolve().parent

QUESTIONS = [
    {"q": "Как называется группа львов?",
     "options": ["Стая", "Прайд", "Табун", "Отряд"], "answer": 2},
    {"q": "Кто в прайде в основном охотится?",
     "options": ["Львицы", "Самцы", "Львята", "Старейшины"], "answer": 1},
    {"q": "У кого из львов есть грива?",
     "options": ["У всех", "Только у львят", "Только у самцов", "Только у львиц"], "answer": 3},
    {"q": "На какое расстояние слышно рёв льва?",
     "options": ["До ста метров", "До километра", "До восьми километров", "До ста километров"], "answer": 3},
    {"q": "Сколько часов в сутки спит лев?",
     "options": ["До четырёх", "До восьми", "До двенадцати", "До двадцати"], "answer": 4},
    {"q": "На каком континенте живёт большинство львов?",
     "options": ["В Африке", "В Австралии", "В Южной Америке", "В Антарктиде"], "answer": 1},
    {"q": "Какая шерсть у новорождённых львят?",
     "options": ["Чёрная", "Белая", "Пятнистая", "Рыжая без пятен"], "answer": 3},
    {"q": "Как называется лес в Индии, где сохранилась небольшая популяция львов?",
     "options": ["Гир", "Амазония", "Тайга", "Сундарбан"], "answer": 1},
    {"q": "Когда львы обычно охотятся?",
     "options": ["Только в полдень", "Ночью или на рассвете", "Только зимой", "Весь день без перерыва"], "answer": 2},
    {"q": "Сколько львят обычно бывает в помёте?",
     "options": ["Один", "От двух до четырёх", "От восьми до десяти", "Больше двадцати"], "answer": 2},
]


def load_player_name():
    try:
        with open(FOLDER / "settings.json", encoding="utf-8") as f:
            return json.load(f).get("player_name", "Игрок")
    except (OSError, ValueError):
        return "Игрок"


def save_player_name(name):
    settings_path = FOLDER / "settings.json"
    data = {}
    try:
        if settings_path.exists():
            with open(settings_path, encoding="utf-8") as f:
                data = json.load(f)
    except (OSError, ValueError):
        data = {}
    data["player_name"] = name
    try:
        with open(settings_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except OSError:
        pass


class QuizApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Викторина про льва")
        self.geometry("560x450")
        self.minsize(480, 410)
        self.configure(padx=20, pady=20)

        self.player_name = load_player_name()
        self.questions = []
        self.index = 0
        self.score = 0
        self.answered = False

        self.container = tk.Frame(self)
        self.container.pack(fill="both", expand=True)

        self.show_start()

    def clear(self):
        for widget in self.container.winfo_children():
            widget.destroy()

    def show_start(self):
        self.clear()
        tk.Label(self.container, text="Викторина про льва",
                 font=("Segoe UI", 20, "bold")).pack(pady=(10, 5))

        self.greeting_label = tk.Label(self.container, text=f"Привет, {self.player_name}!",
                                       font=("Segoe UI", 12))
        self.greeting_label.pack(pady=(0, 12))

        tk.Label(self.container, text="Введите ваше имя:",
                 font=("Segoe UI", 11)).pack()

        self.name_var = tk.StringVar(value="" if self.player_name == "Игрок" else self.player_name)
        self.name_var.trace_add("write", self.update_greeting)
        name_entry = tk.Entry(self.container, textvariable=self.name_var,
                              font=("Segoe UI", 12), width=22, justify="center")
        name_entry.pack(pady=(4, 15))
        name_entry.focus_set()

        tk.Label(self.container, text="Сколько вопросов хочешь?",
                 font=("Segoe UI", 12)).pack()

        self.count_var = tk.IntVar(value=5)
        tk.Spinbox(self.container, from_=2, to=len(QUESTIONS), width=5,
                   textvariable=self.count_var, justify="center",
                   font=("Segoe UI", 14), state="readonly").pack(pady=10)

        tk.Button(self.container, text="Начать", font=("Segoe UI", 12),
                  width=14, command=self.start_game).pack(pady=15)

    def update_greeting(self, *_):
        entered = self.name_var.get().strip()
        display_name = entered if entered else "Игрок"
        self.greeting_label.configure(text=f"Привет, {display_name}!")

    def start_game(self):
        entered = self.name_var.get().strip()
        self.player_name = entered if entered else "Игрок"
        save_player_name(self.player_name)

        try:
            count = int(self.count_var.get())
        except (tk.TclError, ValueError):
            count = 5
        count = max(2, min(count, len(QUESTIONS)))

        self.questions = random.sample(QUESTIONS, count)
        self.index = 0
        self.score = 0
        self.show_question()

    def show_question(self):
        self.clear()
        self.answered = False
        question = self.questions[self.index]
        total = len(self.questions)

        tk.Label(self.container, text=f"Вопрос {self.index + 1} из {total}",
                 font=("Segoe UI", 10)).pack(anchor="w")
        tk.Label(self.container, text=question["q"], font=("Segoe UI", 14, "bold"),
                 wraplength=500, justify="left").pack(anchor="w", pady=(8, 15))

        self.buttons = []
        for number, text in enumerate(question["options"], start=1):
            button = tk.Button(self.container, text=f"{number}. {text}",
                               font=("Segoe UI", 11), anchor="w", padx=10,
                               command=lambda n=number: self.check_answer(n))
            button.pack(fill="x", pady=3)
            self.buttons.append(button)

        self.result_label = tk.Label(self.container, text="", font=("Segoe UI", 11))
        self.result_label.pack(pady=(10, 0))

        self.next_button = tk.Button(self.container, text="Дальше", font=("Segoe UI", 11),
                                     state="disabled", command=self.next_question)
        self.next_button.pack(pady=8)

    def check_answer(self, chosen):
        if self.answered:
            return
        self.answered = True

        question = self.questions[self.index]
        right = question["answer"]

        for number, button in enumerate(self.buttons, start=1):
            if number == right:
                button.configure(bg="#b7e4c7")
            elif number == chosen:
                button.configure(bg="#f4b6b6")
            button.configure(state="disabled")

        if chosen == right:
            self.score += 1
            self.result_label.configure(text="Верно!")
        else:
            self.result_label.configure(text="Неверно.")

        last = self.index == len(self.questions) - 1
        self.next_button.configure(text="Результат" if last else "Дальше", state="normal")

    def next_question(self):
        self.index += 1
        if self.index >= len(self.questions):
            self.show_result()
        else:
            self.show_question()

    def show_result(self):
        self.clear()
        total = len(self.questions)
        tk.Label(self.container, text="Игра окончена",
                 font=("Segoe UI", 20, "bold")).pack(pady=(30, 10))
        tk.Label(self.container, text=f"{self.player_name}, твой результат: {self.score} из {total}",
                 font=("Segoe UI", 14)).pack(pady=10)

        tk.Button(self.container, text="Играть ещё", font=("Segoe UI", 12),
                  width=14, command=self.show_start).pack(pady=(20, 5))
        tk.Button(self.container, text="Выход", font=("Segoe UI", 12),
                  width=14, command=self.destroy).pack()


if __name__ == "__main__":
    QuizApp().mainloop()
