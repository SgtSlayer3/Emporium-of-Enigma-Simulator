import tkinter as tk
from tkinter import messagebox
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
import numpy as np
import seaborn as sns
import threading
import queue
from numba import njit, prange


@njit(fastmath=True, parallel=True)
def jit_simulation_worker(
    simulations,
    target_pearls,
    strategy_id,
    brown_threshold,
    chest_gen_probs,
    pearl_lookups,
):
    """The hyper-optimized JIT-compiled simulation workhorse."""
    keys_needed_list = np.zeros(simulations)
    CHUNK_SIZE = 9000

    # Numba can parallelize this outer loop across all CPU cores
    for i in prange(simulations):
        pearls = 0
        keys_used = 0
        free_refreshes_left = 21

        chest_pool = np.searchsorted(chest_gen_probs, np.random.rand(CHUNK_SIZE))
        pearl_idx = 0

        while pearls < target_pearls:
            if pearl_idx > CHUNK_SIZE - 10:
                chest_pool = np.searchsorted(
                    chest_gen_probs, np.random.rand(CHUNK_SIZE)
                )
                pearl_idx = 0

            board_chests = chest_pool[pearl_idx : pearl_idx + 9]
            pearl_idx += 9

            # --- Strategy Logic ---
            eligible_chest_indices = np.empty(0, dtype=np.int64)
            if strategy_id == 0:  # All Chests
                eligible_chest_indices = np.arange(9)
            else:
                brown_count = np.sum(board_chests == 0)  # Brown ID is 0
                if brown_threshold != -1 and brown_count <= brown_threshold:
                    eligible_chest_indices = np.arange(9)
                elif strategy_id == 1:  # Silver and Gold
                    eligible_chest_indices = np.where(board_chests >= 1)[0]
                elif strategy_id == 2:  # Gold Only
                    eligible_chest_indices = np.where(board_chests == 2)[0]

            if len(eligible_chest_indices) > 0:
                np.random.shuffle(eligible_chest_indices)  # Shuffle in-place

                # This Python loop is now compiled to fast machine code
                for chest_idx in eligible_chest_indices:
                    chest_type = board_chests[chest_idx]

                    # Manual pearl lookup optimized for Numba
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

                    keys_used += 60
                    if pearls >= target_pearls:
                        break

            if pearls >= target_pearls:
                break

            if free_refreshes_left > 0:
                free_refreshes_left -= 1
            else:
                keys_used += 90

        keys_needed_list[i] = keys_used

    return keys_needed_list


class KeysNeededForPearls(tk.Frame):
    def __init__(self, parent, controller):
        super().__init__(parent)
        self.controller = controller
        self.strategy_var = tk.StringVar(value="All Chests")

        # === DATA SETUP FOR NUMBA ===
        # The data must be defined before create_widgets() is called.
        self.STRATEGY_MAP = {
            "All Chests": 0,
            "Silver and Gold Chests": 1,
            "Gold Chests": 2,
        }
        self.CHEST_GEN_PROBS_CUMULATIVE = np.array([0.675, 0.675 + 0.24, 1.0])
        self.PEARL_LOOKUPS = np.array(
            [
                # Brown Chest (ID 0)
                [[0.003, 100], [0.11, 6], [0.515, 2], [1.0, 0]],
                # Silver Chest (ID 1)
                [[0.005, 100], [0.065, 20], [0.485, 6], [1.0, 0]],
                # Gold Chest (ID 2)
                [[0.02, 100], [0.08, 50], [0.50, 20], [1.0, 0]],
            ]
        )

        # Now that the data attributes exist, we can create the widgets safely.
        self.create_widgets()

    def create_widgets(self):
        # Back button
        back_button = tk.Button(
            self, text="Back", command=lambda: self.controller.show_frame("MainMenu")
        )
        back_button.pack(anchor="nw", padx=5, pady=5)

        # UI Elements (Pearl goal, strategy, etc.)
        tk.Label(self, text="Enter amount of pearls:").pack(anchor="w", padx=10, pady=5)
        self.pearls_entry = tk.Entry(self)
        self.pearls_entry.pack(anchor="w", padx=10)
        self.pearls_entry.insert(0, "1500")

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
            target_pearls = int(self.pearls_entry.get())
            simulations = int(self.simulations_entry.get())
            strategy_name = self.strategy_var.get()
            strategy_id = self.STRATEGY_MAP[strategy_name]

            # Use -1 as a sentinel value if threshold is not provided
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
                target_pearls,
                strategy_id,
                brown_threshold,
                self.result_queue,
            ),
            daemon=True,
        )
        thread.start()
        self.after(100, self._check_for_result)

    def launch_jit_worker(
        self, simulations, target_pearls, strategy_id, brown_threshold, q
    ):
        """Helper function to call the JIT-compiled global function."""
        # This call will be slow the VERY FIRST time as Numba compiles the function.
        # Subsequent calls will be extremely fast.
        result = jit_simulation_worker(
            simulations,
            target_pearls,
            strategy_id,
            brown_threshold,
            self.CHEST_GEN_PROBS_CUMULATIVE,
            self.PEARL_LOOKUPS,
        )
        q.put(result)

    def _check_for_result(self):
        """Periodically check if the simulation thread has finished."""
        try:
            result = self.result_queue.get_nowait()
            self.simulate_button.config(state="normal", text="Run Simulation")
            self.plot_graph(result)
        except queue.Empty:
            self.after(100, self._check_for_result)

    def plot_graph(self, keys_needed_list):
        # This function can now handle NumPy arrays directly
        window = tk.Toplevel(self)
        window.title("Keys needed per Simulation")
        fig, ax = plt.subplots(figsize=(8, 6))

        ax.hist(
            keys_needed_list, bins=20, color="skyblue", edgecolor="black", alpha=0.7
        )
        avg_keys = np.mean(keys_needed_list)
        ax.axvline(
            avg_keys,
            color="red",
            linestyle="dashed",
            linewidth=2,
            label=f"Avg: {avg_keys:.2f}",
        )

        percentiles = [1, 5, 10, 25, 50, 75, 90, 95, 99]
        percentile_values = np.percentile(keys_needed_list, percentiles)
        for p, value in zip(percentiles, percentile_values):
            ax.axvline(
                value,
                color="green",
                linestyle="dotted",
                linewidth=1,
                label=f"{p}%: {value:.0f}",
            )

        ax.set_title("Keys Needed to reach target pearls")
        ax.set_xlabel("Keys")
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
