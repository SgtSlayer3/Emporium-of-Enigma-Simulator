import tkinter as tk
from tkinter import messagebox
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
import numpy as np
import seaborn as sns
import threading
import queue
from numba import njit, prange


# ==============================================================================
# Numba JIT-Compiled Worker Function
# ==============================================================================
@njit(fastmath=True, parallel=True)
def jit_simulation_worker_rewards(
    simulations,
    total_keys,
    strategy_id,
    brown_threshold,
    chest_gen_probs,
    pearl_lookups,
):
    """The hyper-optimized JIT-compiled simulation workhorse for rewards from keys."""
    pearls_gained_list = np.zeros(simulations)

    # Numba parallelizes this outer loop across all the CPU cores
    for i in prange(simulations):
        keys_left = total_keys
        pearls = 0
        free_refreshes_left = 21
        max_refreshes = 21 + (keys_left // 90)

        # This inner Python loop is compiled to fast machine code by Numba
        for board_num in range(max_refreshes):
            if keys_left < 60:
                break

            # Generate one board at a time
            board_chests = np.searchsorted(chest_gen_probs, np.random.rand(9))

            # --- Strategy Logic ---
            eligible_chest_indices = np.empty(0, dtype=np.int64)
            if strategy_id == 0:  # All Chests
                eligible_chest_indices = np.arange(9)
            else:
                brown_count = np.sum(board_chests == 0)
                if brown_threshold != -1 and brown_count <= brown_threshold:
                    eligible_chest_indices = np.arange(9)
                elif strategy_id == 1:  # Silver/Gold
                    eligible_chest_indices = np.where(board_chests >= 1)[0]
                elif strategy_id == 2:  # Gold Only
                    eligible_chest_indices = np.where(board_chests == 2)[0]

            num_eligible = len(eligible_chest_indices)
            if num_eligible > 0:
                num_can_afford = keys_left // 60

                # Process only the chests we can afford
                if num_can_afford < num_eligible:
                    np.random.shuffle(eligible_chest_indices)
                    indices_to_process = eligible_chest_indices[:num_can_afford]
                else:
                    indices_to_process = eligible_chest_indices

                # Get pearls for opened chests
                for chest_idx in indices_to_process:
                    chest_type = board_chests[chest_idx]
                    lookup = pearl_lookups[chest_type]
                    roll = np.random.rand()

                    if roll < lookup[0, 0]:
                        pearls += lookup[0, 1]
                    elif roll < lookup[1, 0]:
                        pearls += lookup[1, 1]
                    elif roll < lookup[2, 0]:
                        pearls += lookup[2, 1]
                    else:
                        pearls += lookup[3, 1]

                keys_left -= len(indices_to_process) * 60

            # --- Board Refresh Cost Logic ---
            if free_refreshes_left > 0:
                free_refreshes_left -= 1
            else:
                if keys_left >= 90:
                    keys_left -= 90
                else:
                    break

        pearls_gained_list[i] = pearls

    return pearls_gained_list


class RewardsFromKeys(tk.Frame):
    def __init__(self, parent, controller):
        super().__init__(parent)
        self.controller = controller
        self.strategy_var = tk.StringVar(value="All Chests")

        # === DATA SETUP FOR NUMBA ===
        self.STRATEGY_MAP = {
            "All Chests": 0,
            "Silver and Gold Chests": 1,
            "Gold Chests": 2,
        }
        self.CHEST_GEN_PROBS_CUMULATIVE = np.array([0.675, 0.675 + 0.24, 1.0])
        self.PEARL_LOOKUPS = np.array(
            [
                [[0.003, 100], [0.11, 6], [0.515, 2], [1.0, 0]],
                [[0.005, 100], [0.065, 20], [0.485, 6], [1.0, 0]],
                [[0.02, 100], [0.08, 50], [0.50, 20], [1.0, 0]],
            ]
        )

        self.create_widgets()

    def create_widgets(self):
        back_button = tk.Button(
            self, text="Back", command=lambda: self.controller.show_frame("MainMenu")
        )
        back_button.pack(anchor="nw", padx=5, pady=5)
        tk.Label(self, text="Enter amount of keys:").pack(anchor="w", padx=10, pady=5)
        self.keys_entry = tk.Entry(self)
        self.keys_entry.pack(anchor="w", padx=10)
        tk.Label(self, text="Chest Opening Strategy:").pack(anchor="w", padx=10, pady=5)
        for strat in self.STRATEGY_MAP.keys():
            tk.Radiobutton(
                self,
                text=strat,
                variable=self.strategy_var,
                value=strat,
                command=self.toggle_brown_chest_input,
            ).pack(anchor="w", padx=20)
        self.brown_frame = tk.Frame(self)
        self.brown_frame.pack(anchor="w", padx=20, pady=5)
        self.brown_widgets = []
        self.brown_widgets.append(
            tk.Label(self.brown_frame, text="Open all if there are")
        )
        self.brown_widgets[-1].pack(side="left")
        self.brown_entry = tk.Entry(self.brown_frame, width=4)
        self.brown_widgets.append(self.brown_entry)
        self.brown_entry.pack(side="left", padx=5)
        self.brown_widgets.append(
            tk.Label(self.brown_frame, text="or fewer brown chests available")
        )
        self.brown_widgets[-1].pack(side="left")
        tk.Label(self, text="Number of simulations:").pack(
            anchor="w", padx=10, pady=(20, 5)
        )
        self.simulations_entry = tk.Entry(self)
        self.simulations_entry.pack(anchor="w", padx=10)
        self.simulations_entry.insert(0, "50000")
        self.simulate_button = tk.Button(
            self, text="Run Simulation", command=self.run_simulation
        )
        self.simulate_button.pack(anchor="w", padx=10, pady=10)
        self.toggle_brown_chest_input()

    def toggle_brown_chest_input(self):
        if self.strategy_var.get() == "All Chests":
            for widget in self.brown_widgets:
                widget.pack_forget()
            self.controller.geometry("400x345")
        else:
            for widget in self.brown_widgets:
                widget.pack(side="left", padx=2)
            self.controller.geometry("400x345")

    def run_simulation(self):
        """Prepares data and launches the JIT-compiled simulation worker."""
        try:
            total_keys = int(self.keys_entry.get())
            simulations = int(self.simulations_entry.get())
            strategy_name = self.strategy_var.get()
            strategy_id = self.STRATEGY_MAP[strategy_name]
            brown_threshold = (
                int(self.brown_entry.get())
                if strategy_name != "All Chests" and self.brown_entry.get()
                else -1
            )
        except (ValueError, KeyError):
            tk.messagebox.showerror(
                "Invalid Input", "Please enter valid numbers for all fields."
            )
            return

        self.simulate_button.config(state="disabled", text="Compiling & Simulating...")
        self.result_queue = queue.Queue()

        thread = threading.Thread(
            target=self.launch_jit_worker,
            args=(
                simulations,
                total_keys,
                strategy_id,
                brown_threshold,
                self.result_queue,
            ),
            daemon=True,
        )
        thread.start()
        self.after(100, self._check_for_result)

    def launch_jit_worker(
        self, simulations, total_keys, strategy_id, brown_threshold, q
    ):
        """Helper function to call the JIT-compiled global function."""
        result = jit_simulation_worker_rewards(
            simulations,
            total_keys,
            strategy_id,
            brown_threshold,
            self.CHEST_GEN_PROBS_CUMULATIVE,
            self.PEARL_LOOKUPS,
        )
        q.put(result)

    def _check_for_result(self):
        try:
            result = self.result_queue.get_nowait()
            self.simulate_button.config(state="normal", text="Run Simulation")
            self.plot_graph(result)
        except queue.Empty:
            self.after(100, self._check_for_result)

    def plot_graph(self, pearls_gained_list):
        window = tk.Toplevel(self)
        window.title("Pearls Gained per Simulation")
        fig, ax = plt.subplots(figsize=(8, 6))
        ax.hist(
            pearls_gained_list, bins=20, color="skyblue", edgecolor="black", alpha=0.7
        )
        avg_pearls = np.mean(pearls_gained_list)
        ax.axvline(
            avg_pearls,
            color="red",
            linestyle="dashed",
            linewidth=2,
            label=f"Avg: {avg_pearls:.2f}",
        )
        ax.set_title("Pearls Gained with Given Keys")
        ax.set_xlabel("Pearls Gained")
        ax.set_ylabel("Number of Simulations")
        ax.legend()
        side_text = ax.text(
            0.67,
            0.88,
            "",
            transform=ax.transAxes,
            fontsize=10,
            va="top",
            ha="left",
            bbox=dict(facecolor="white", edgecolor="black"),
        )

        def on_hover(event):
            if event.inaxes == ax:
                for annotation in ax.texts:
                    if annotation != side_text:
                        annotation.remove()
                for bar in bars:
                    if bar.contains(event)[0]:
                        height = bar.get_height()
                        bar_range = (
                            f"{int(bar.get_x())} - {int(bar.get_x()+bar.get_width())}"
                        )
                        cumulative_percentile = (
                            sum(
                                [
                                    b.get_height()
                                    for b in bars
                                    if b.get_x() + b.get_width()
                                    <= bar.get_x() + bar.get_width()
                                ]
                            )
                            / sum([b.get_height() for b in bars])
                        ) * 100
                        ax.annotate(
                            f"{int(height)}",
                            xy=(bar.get_x() + bar.get_width() / 2, height),
                            xytext=(0, 3),
                            textcoords="offset points",
                            ha="center",
                            fontsize=8,
                            color="black",
                        )
                        side_text.set_text(
                            f"Range: {bar_range}\nPercentile: {cumulative_percentile:.2f}% < {int(bar.get_x()+bar.get_width())}"
                        )
                        fig.canvas.draw_idle()
                        break

        bars = ax.patches
        fig.canvas.mpl_connect("motion_notify_event", on_hover)
        canvas = FigureCanvasTkAgg(fig, master=window)
        canvas.draw()
        canvas.get_tk_widget().pack()
