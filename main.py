#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
StandFacile-mac — Gestionale semplice per stand / proloco (macOS friendly)
VERSIONE TOUCH-FRIENDLY CON NUOVE FEATURE AVANZATE
- Interfaccia touch-friendly con pulsanti grandi
- Colori diversi per categoria o per singolo prodotto
- Logo personalizzabile sugli scontrini
- Editor avanzato per scontrini con formattazione
- NUOVO: Editor listino avanzato con opzioni per prodotto
- NUOVO: Stampe personalizzate multiple per singolo prodotto (es. degustazioni)
- NUOVO: Layout riorganizzato e più reattivo

--- MODIFICHE E MIGLIORAMENTI APPORTATI ---
- CORRETTO: Bug di stampa con stampante di sistema (ora è immediata e veloce).
- CORRETTO: Bug del pulsante "Salva e Chiudi" nell'editor listino avanzato.
- CORRETTO: Bug delle stampe extra che non funzionavano con stampanti ESC/POS.
- NUOVO: Gestione multi-stampante con enrutado automatico per reparto/categoria.
- NUOVO: Finestra dedicata "Gestione Stampanti" per configurare tutti i dispositivi.
- NUOVO: Opzioni di stampa granulari per il contenuto dello scontrino (ID, data, tavolo).
- NUOVO: Modalità di raggruppamento per le comande (un foglietto per riga articolo con quantità).
"""
from __future__ import annotations
import csv, sys, os, subprocess, platform, webbrowser, json, shutil, time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any
import base64
from PIL import Image, ImageTk
import io

# --- NUOVA DIPENDENZA: Interfaccia grafica moderna ---
import ttkbootstrap as ttk
from ttkbootstrap.constants import *
from tkinter import messagebox, simpledialog, filedialog, font, colorchooser
import tkinter as tk

# --- DIPENDENZA OPZIONALE: Stampa termica ---
try:
    from escpos.printer import Usb, Network
    ESCPOS_AVAILABLE = True
except ImportError:
    ESCPOS_AVAILABLE = False

APP_TITLE = "Easy Vendite - POS System Avanzato"
CURRENCY = "€"

# Colori per categorie
CATEGORY_COLORS = {
    "Cucina": "#FF6B6B",      # Rosso
    "Bar": "#4ECDC4",         # Turchese
    "Bevande": "#45B7D1",     # Blu
    "Dolci": "#F7DC6F",       # Giallo
    "Antipasti": "#BB8FCE",   # Viola
    "Primi": "#F1948A",       # Rosa
    "Secondi": "#82E0AA",     # Verde chiaro
    "Contorni": "#F8C471",    # Arancione
    "Vari": "#AED6F1",        # Azzurro
    "Default": "#E8E8E8"      # Grigio
}

# --- MODIFICA PER LA DISTRIBUZIONE ---
def get_base_path():
    """ Ottiene il percorso di base corretto per l'applicazione. """
    if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
        return Path(sys._MEIPASS)
    else:
        return Path(__file__).resolve().parent

BASE_DIR = get_base_path()
if getattr(sys, 'frozen', False):
    WRITABLE_DIR = Path(sys.executable).parent
else:
    WRITABLE_DIR = Path(__file__).resolve().parent

DATA_DIR = WRITABLE_DIR / "data"
SALES_DIR = DATA_DIR / "sales"
BACKUP_DIR = DATA_DIR / "backups"
PRODUCTS_FILE = DATA_DIR / "products.csv"
SETTINGS_FILE = DATA_DIR / "settings.json"

INITIAL_PRODUCTS_FILE = BASE_DIR / "data" / "products.csv"
INITIAL_SETTINGS_FILE = BASE_DIR / "data" / "settings.json"

# ----------------------- Utility -----------------------
def ensure_dirs() -> None:
    """Crea le cartelle necessarie e copia i file di default se non esistono."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SALES_DIR.mkdir(parents=True, exist_ok=True)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    if not PRODUCTS_FILE.exists() and INITIAL_PRODUCTS_FILE.exists():
        shutil.copy(INITIAL_PRODUCTS_FILE, PRODUCTS_FILE)
    if not SETTINGS_FILE.exists() and INITIAL_SETTINGS_FILE.exists():
        shutil.copy(INITIAL_SETTINGS_FILE, SETTINGS_FILE)

def money(value: float) -> str:
    return f"{CURRENCY} {value:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")

def today_sales_path() -> Path:
    d = datetime.now().strftime("%Y-%m-%d")
    return SALES_DIR / f"{d}-sales.csv"

def append_sale_line(receipt_id: str, table_number: str, item_name: str, unit_price: float, qty: int, subtotal: float, method: str) -> None:
    path = today_sales_path()
    is_new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if is_new:
            writer.writerow(["timestamp","receipt_id", "table_number", "item","unit_price","qty","subtotal","payment_method"])
        writer.writerow([
            datetime.now().isoformat(timespec="seconds"),
            receipt_id,
            table_number,
            item_name,
            f"{unit_price:.2f}",
            qty,
            f"{subtotal:.2f}",
            method
        ])

def aggregate_today_sales() -> Tuple[List[Tuple[str,int,float]], int, float]:
    path = today_sales_path()
    summary: Dict[str, Tuple[int,float]] = {}
    total_receipts = 0
    total_revenue = 0.0
    if not path.exists(): return [],0,0.0
    with path.open("r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        seen_receipts = set()
        for row in reader:
            item = row.get("item","")
            qty = int(float(row.get("qty","0") or 0))
            subtotal = float(row.get("subtotal","0") or 0)
            rid = row.get("receipt_id","")
            if rid and rid not in seen_receipts:
                seen_receipts.add(rid)
                total_receipts += 1
            if item:
                q, rev = summary.get(item,(0,0.0))
                summary[item] = (q+qty, rev+subtotal)
            total_revenue += subtotal
    rows = sorted(((name,q,rev) for name,(q,rev) in summary.items()), key=lambda x:x[2], reverse=True)
    return rows, total_receipts, total_revenue

def next_receipt_id() -> str:
    base = datetime.now().strftime("%Y%m%d")
    path = today_sales_path()
    n=1
    if path.exists():
        with path.open("r", newline="", encoding="utf-8") as f:
            try:
                reader = csv.DictReader(f)
                ids = [row.get("receipt_id","") for row in reader]
                for rid in reversed(ids):
                    if rid.startswith(base+"-"):
                        try: k=int(rid.split("-")[-1]); n=k+1; break
                        except Exception: pass
            except Exception:
                pass # File might be empty or malformed
    return f"{base}-{n:03d}"

def load_image_as_base64(image_path: str) -> str:
    """Converte un'immagine in base64 per il salvataggio nelle impostazioni"""
    try:
        with open(image_path, 'rb') as img_file:
            return base64.b64encode(img_file.read()).decode('utf-8')
    except Exception:
        return ""

def base64_to_image(base64_str: str) -> Image.Image:
    """Converte una stringa base64 in oggetto PIL Image"""
    try:
        image_data = base64.b64decode(base64_str)
        return Image.open(io.BytesIO(image_data))
    except Exception:
        return None

# ----------------------- GUI App -----------------------
class StandFacileApp(ttk.Window):
    def __init__(self):
        super().__init__(themename="litera")
        ensure_dirs()
        
        self.settings = {}
        self.load_settings()

        self.price_items: List[Dict[str, Any]] = []
        self.load_price_list()

        self.filtered_items = list(self.price_items)
        self.cart: Dict[str,Dict[str,float]] = {}
        self.current_receipt_id: Optional[str] = None
        self.discount_amount = 0.0
        self.promo_applied = None
        self.final_total = 0.0
        self.var_received_amount = ttk.StringVar()
        self.var_change = ttk.StringVar(value=money(0))
        
        self.touch_font = font.Font(size=14, weight="bold")
        self.big_font = font.Font(size=16, weight="bold")
        
        self.title(APP_TITLE)
        self.geometry("1400x900")
        self.minsize(1200, 800)
        self.protocol("WM_DELETE_WINDOW", self.on_closing)
        
        self._build_menu()
        self._build_layout()
        self._update_categories_combo()
        self.toggle_table_management_ui()

        self._apply_filter()
        self._update_total()
        self._refresh_favorites_bar()

        self.run_backup()

    def on_closing(self):
        self.save_price_list()
        self.save_settings()
        self.destroy()

    def _build_menu(self):
        menubar = ttk.Menu(self)
        m_file = ttk.Menu(menubar, tearoff=0)
        m_file.add_command(label="Apri cartella dati", command=lambda:webbrowser.open(DATA_DIR.as_uri()))
        m_file.add_separator()
        m_file.add_command(label="Esci", command=self.on_closing)
        menubar.add_cascade(label="File", menu=m_file)
        
        m_tools = ttk.Menu(menubar, tearoff=0)
        m_tools.add_command(label="Report di oggi", command=self.show_daily_report)
        m_tools.add_command(label="Storico vendite...", command=self.show_sales_history)
        m_tools.add_command(label="Ordini di oggi (Ristampa)...", command=self.show_todays_orders)
        m_tools.add_separator()
        m_tools.add_command(label="Azzera carrello", command=self.cmd_clear_cart)
        m_tools.add_separator()
        m_tools.add_command(label="Reset Vendite Giornaliere", command=self.cmd_reset_daily_sales)
        menubar.add_cascade(label="Strumenti", menu=m_tools)

        m_manage = ttk.Menu(menubar, tearoff=0)
        m_manage.add_command(label="Aggiungi Prodotto Veloce", command=self.cmd_add_simple_product)
        m_manage.add_command(label="Gestione Listino Avanzata", command=self.open_advanced_price_list_editor)
        m_manage.add_command(label="Importa listino da CSV...", command=self.import_price_list)
        m_manage.add_separator()
        m_manage.add_command(label="Opzioni Avanzate...", command=self.edit_advanced_options)
        m_manage.add_command(label="Editor Scontrini Avanzato...", command=self.open_receipt_editor)
        m_manage.add_command(label="Modifica Talloncini Manuali", command=self.edit_tags_template)
        m_manage.add_command(label="Gestione Stampanti...", command=self.open_printer_management)
        m_manage.add_command(label="Gestisci Codici Promo...", command=self.edit_promo_codes)
        m_manage.add_separator()
        m_manage.add_command(label="Imposta Password Gestione...", command=self.set_management_password)
        menubar.add_cascade(label="Gestione", menu=m_manage)

        m_help = ttk.Menu(menubar, tearoff=0)
        m_help.add_command(label="Guida rapida", command=self.show_quick_help)
        m_help.add_command(label="Informazioni", command=lambda:messagebox.showinfo(APP_TITLE,f"{APP_TITLE}\nSemplice gestionale per stand — Versione Touch-Friendly"))
        menubar.add_cascade(label="Aiuto", menu=m_help)
        self.config(menu=menubar)

    def show_todays_orders(self):
        try:
            TodayOrdersWindow(self)
        except FileNotFoundError:
            messagebox.showinfo(APP_TITLE, "Nessuna vendita registrata oggi.")
        except Exception as e:
            messagebox.showerror(APP_TITLE, f"Errore apertura ordini di oggi: {e}")

    def _build_layout(self):
        root = ttk.Frame(self, padding=10)
        root.pack(fill=BOTH, expand=True)
        root.rowconfigure(0, weight=1)
        root.columnconfigure(0, weight=1)

        self.main_pane = ttk.PanedWindow(root, orient=HORIZONTAL)
        self.main_pane.grid(row=0, column=0, sticky="nsew")

        self.left_pane = ttk.Frame(self.main_pane, padding=(10, 0))
        self.main_pane.add(self.left_pane, weight=3)
        self.left_pane.rowconfigure(1, weight=1)
        self.left_pane.columnconfigure(0, weight=1)
        
        self._build_header(self.left_pane)
        self._build_product_grid(self.left_pane)

        self.right_pane = ttk.Frame(self.main_pane, padding=15)
        self.main_pane.add(self.right_pane, weight=2)
        self._build_cart(self.right_pane)


    def toggle_table_management_ui(self):
        if self.settings.get("table_management_enabled", False):
            self.table_frame.pack(side=LEFT, padx=30)
        else:
            self.table_frame.pack_forget()

    def _build_header(self, parent):
        header_frame = ttk.Frame(parent)
        header_frame.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        header_frame.columnconfigure(0, weight=1)

        search_cat_frame = ttk.Frame(header_frame)
        search_cat_frame.grid(row=0, column=0, sticky="ew")
        
        search_frame = ttk.Frame(search_cat_frame)
        search_frame.pack(side=LEFT, fill=X, expand=True, padx=(0, 10))
        ttk.Label(search_frame, text="Cerca:", font=self.touch_font).pack(side=LEFT, padx=(0, 8))
        self.var_search = ttk.StringVar()
        ent = ttk.Entry(search_frame, textvariable=self.var_search, font=self.touch_font)
        ent.pack(side=LEFT, fill=X, expand=True, ipady=5)
        ent.bind("<KeyRelease>", lambda e: self._apply_filter())

        self.var_cat = ttk.StringVar(value="Tutte le categorie")
        self.cat_combo = ttk.Combobox(search_cat_frame, values=[], textvariable=self.var_cat,
                                     state="readonly", width=25, font=self.touch_font)
        self.cat_combo.pack(side=LEFT, ipady=5)
        self.cat_combo.bind("<<ComboboxSelected>>", lambda e: self._apply_filter())

        table_fav_frame = ttk.Frame(header_frame)
        table_fav_frame.grid(row=1, column=0, sticky="ew", pady=(10,0))

        self.table_frame = ttk.Frame(table_fav_frame)
        self.table_frame.pack(side=LEFT, anchor='w')
        ttk.Label(self.table_frame, text="Tavolo N°:", font=self.touch_font).pack(side=LEFT)
        self.var_table_number = ttk.StringVar()
        ttk.Entry(self.table_frame, textvariable=self.var_table_number, width=6,
                 font=self.touch_font).pack(side=LEFT, ipady=4, padx=5)

        self.favorites_bar = ttk.Frame(table_fav_frame)
        self.favorites_bar.pack(side=RIGHT, fill=X, expand=True, anchor='e')
        ttk.Label(self.favorites_bar, text="Preferiti:", font=self.touch_font).pack(side=LEFT, padx=(15,10))

    def _build_product_grid(self, parent):
        parent.rowconfigure(1, weight=1)
        parent.columnconfigure(0, weight=1)

        container = ttk.Frame(parent)
        container.grid(row=1, column=0, sticky="nsew")
        container.rowconfigure(0, weight=1)
        container.columnconfigure(0, weight=1)

        self.canvas = ttk.Canvas(container, highlightthickness=0, borderwidth=0)
        vsb = ttk.Scrollbar(container, orient="vertical", command=self.canvas.yview, bootstyle="round")
        
        self.products_frame = ttk.Frame(self.canvas, padding=5)
        self.products_frame.bind("<Configure>", 
                               lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        
        self.canvas.create_window((0,0), window=self.products_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=vsb.set)
        
        self.canvas.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        
        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)
        self.canvas.bind_all("<Button-4>", self._on_mousewheel)
        self.canvas.bind_all("<Button-5>", self._on_mousewheel)

    def _on_mousewheel(self, event):
        if event.num == 4:
            self.canvas.yview_scroll(-1, "units")
        elif event.num == 5:
            self.canvas.yview_scroll(1, "units")
        else:
            self.canvas.yview_scroll(int(-1*(event.delta/120)), "units")

    def _build_cart(self, parent):
        parent.rowconfigure(1, weight=1)
        parent.columnconfigure(0, weight=1)

        header_frame = ttk.Frame(parent)
        header_frame.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        header_frame.columnconfigure(1, weight=1)
        ttk.Label(header_frame, text="Cassa", font=self.big_font).grid(row=0, column=0, sticky="w")
        
        self.var_total = ttk.StringVar(value=money(0))
        ttk.Label(header_frame, textvariable=self.var_total, font=self.big_font, 
                 anchor="e").grid(row=0, column=1, sticky="e")

        tree_container = ttk.Frame(parent)
        tree_container.grid(row=1, column=0, sticky="nsew", pady=5)
        tree_container.rowconfigure(0, weight=1)
        tree_container.columnconfigure(0, weight=1)

        columns = ("item", "qty", "subtotal")
        self.tree = ttk.Treeview(tree_container, columns=columns, show="headings", bootstyle="primary")
        self.tree.heading("item", text="Articolo")
        self.tree.heading("qty", text="Qtà")
        self.tree.heading("subtotal", text="Subtotale")
        self.tree.column("item", stretch=True)
        self.tree.column("qty", width=50, anchor="center", stretch=False)
        self.tree.column("subtotal", width=90, anchor="e", stretch=False)
        self.tree.grid(row=0, column=0, sticky="nsew")
        
        cart_vsb = ttk.Scrollbar(tree_container, orient="vertical", command=self.tree.yview, bootstyle="round")
        cart_vsb.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=cart_vsb.set)

        cart_btns_frame = ttk.Frame(parent)
        cart_btns_frame.grid(row=2, column=0, sticky="ew", pady=5)
        
        btn_style = "secondary-outline"
        btn_padding = {'padx': 2, 'ipady': 8, 'fill': X, 'expand': True}
        ttk.Button(cart_btns_frame, text="+1", command=lambda: self.cmd_change_qty(+1), bootstyle=btn_style).pack(side=LEFT, **btn_padding)
        ttk.Button(cart_btns_frame, text="-1", command=lambda: self.cmd_change_qty(-1), bootstyle=btn_style).pack(side=LEFT, **btn_padding)
        ttk.Button(cart_btns_frame, text="Rimuovi", command=self.cmd_remove_selected, bootstyle="danger-outline").pack(side=LEFT, **btn_padding)
        ttk.Button(cart_btns_frame, text="Azzera", command=self.cmd_clear_cart, bootstyle="warning-outline").pack(side=LEFT, **btn_padding)
        
        discount_frame = ttk.Frame(parent)
        discount_frame.grid(row=3, column=0, sticky="ew", pady=8)
        discount_frame.columnconfigure(0, weight=1)
        
        self.var_discount = ttk.StringVar()
        entry_discount = ttk.Entry(discount_frame, textvariable=self.var_discount, font=self.touch_font, width=12)
        entry_discount.grid(row=0, column=0, sticky='ew', ipady=4)
        
        btn_discount_frame = ttk.Frame(discount_frame)
        btn_discount_frame.grid(row=0, column=1, sticky='e', padx=(5,0))
        ttk.Button(btn_discount_frame, text="Applica Sconto", command=self.cmd_apply_discount, bootstyle="info-outline").pack(side=LEFT, ipady=8)
        ttk.Button(btn_discount_frame, text="Promo", command=self.cmd_apply_promo, bootstyle="warning-outline").pack(side=LEFT, ipady=8, padx=5)

        change_frame = ttk.Frame(parent)
        change_frame.grid(row=4, column=0, sticky="ew", pady=8)
        change_frame.columnconfigure(1, weight=1)
        
        ttk.Label(change_frame, text="Ricevuto:", font=self.touch_font).pack(side=LEFT, padx=(0, 5))
        entry_received = ttk.Entry(change_frame, textvariable=self.var_received_amount, font=self.touch_font)
        entry_received.pack(side=LEFT, fill=X, expand=True, ipady=4)
        self.var_received_amount.trace_add("write", self._update_change)

        self.lbl_change = ttk.Label(change_frame, textvariable=self.var_change, font=self.big_font, bootstyle="success")
        self.lbl_change.pack(side=RIGHT, padx=(10,0))
        ttk.Label(change_frame, text="Resto:", font=self.touch_font).pack(side=RIGHT)
        
        actions_frame = ttk.Frame(parent)
        actions_frame.grid(row=5, column=0, sticky="ew", pady=(15, 5))
        actions_frame.columnconfigure(0, weight=1)
        
        ttk.Button(actions_frame, text="Paga e Stampa", command=self.cmd_checkout, 
                  bootstyle="success",).pack(fill=X, ipady=15, pady=2)
        ttk.Button(actions_frame, text="Stampa Talloncino Manuale", command=self.cmd_print_tag, 
                  bootstyle="info").pack(fill=X, ipady=10, pady=2)
        ttk.Button(actions_frame, text="Nuovo Scontrino", command=self.cmd_new_receipt, 
                  bootstyle="primary-outline").pack(fill=X, ipady=10, pady=2)
        
        bottom_actions = ttk.Frame(parent)
        bottom_actions.grid(row=6, column=0, sticky="sew", pady=(10,0))
        ttk.Button(bottom_actions, text="Ingrandisci/Ripristina Cassa", command=self.toggle_cart_fullscreen, 
                  bootstyle="light").pack(fill=X, ipady=8)


    def toggle_cart_fullscreen(self):
        try:
            is_hidden = self.main_pane.pane(self.left_pane, "hide")
            self.main_pane.pane(self.left_pane, hide=not is_hidden)
        except tk.TclError:
            self.main_pane.pane(self.left_pane, hide=True)


    def cmd_add_custom_item(self):
        price = simpledialog.askfloat("Articolo Vario", "Inserisci l'importo:", parent=self, minvalue=0.01)
        if price is None or price <= 0:
            return

        name = simpledialog.askstring("Articolo Vario", "Inserisci il nome dell'articolo:", initialvalue="Vario", parent=self)
        if not name:
            return

        item_data = {"name": name, "price": price, "category": "Vari", "ticket_text": name.upper(), "button_color": None, "advanced_print": "[]"}
        self.cmd_add_to_cart(item_data)
    
    def _refresh_products(self):
        for w in self.products_frame.winfo_children():
            w.destroy()

        self.products_frame.columnconfigure(0, weight=1)
        
        padding = 10
        num_columns = 3

        f_custom = ttk.Frame(self.products_frame)
        f_custom.grid(row=0, column=0, padx=padding/2, pady=(padding/2, 15), sticky="ew")
        btn_custom = ttk.Button(f_custom, text="+ Articolo Vario", command=self.cmd_add_custom_item, bootstyle="success")
        btn_custom.pack(fill=BOTH, expand=True, ipady=20)
        
        products_by_category: Dict[str, List[Dict]] = {}
        for item in self.filtered_items:
            category = item.get("category", "Vari")
            if category not in products_by_category:
                products_by_category[category] = []
            products_by_category[category].append(item)
        
        sorted_categories = sorted(products_by_category.keys())

        button_idx_counter = 0
        
        main_layout_row = 1
        for category_name in sorted_categories:
            category_frame = ttk.LabelFrame(self.products_frame, text=category_name, padding=10)
            category_frame.grid(row=main_layout_row, column=0, sticky="nsew", pady=10)
            main_layout_row += 1
            
            for i in range(num_columns):
                category_frame.columnconfigure(i, weight=1)

            products_in_cat = products_by_category[category_name]

            for i, item in enumerate(products_in_cat):
                custom_color = item.get("button_color")
                bg_color = custom_color if custom_color else CATEGORY_COLORS.get(category_name, CATEGORY_COLORS["Default"])
                
                row = i // num_columns
                col = i % num_columns
                
                style_name = f"Product.{button_idx_counter}.TButton"
                style = ttk.Style.get_instance()
                
                try:
                    r, g, b = self.winfo_rgb(bg_color)
                    brightness = (r * 299 + g * 587 + b * 114) / 1000
                    text_color = "black" if brightness > 32768 else "white"
                except:
                    text_color = "black"

                style.configure(style_name, background=bg_color, foreground=text_color,
                                font=self.touch_font, borderwidth=0, relief='flat')
                style.map(style_name,
                    background=[('active', '#ffffff')],
                    relief=[('pressed', 'sunken'), ('!pressed', 'flat')])

                btn_text = f'{item["name"]}\n{money(item["price"])}'
                
                btn = ttk.Button(category_frame, text=btn_text, style=style_name,
                                 command=lambda itm=item: self.cmd_add_to_cart(itm))
                btn.grid(row=row, column=col, padx=padding/2, pady=padding/2, sticky="nsew", ipady=20)

                button_idx_counter += 1

    def _apply_filter(self):
        text = self.var_search.get().lower()
        cat = self.var_cat.get()
        self.filtered_items = [i for i in self.price_items 
                              if (text in i["name"].lower()) and 
                                 (cat=="Tutte le categorie" or i["category"]==cat)]
        self._refresh_products()

    def cmd_add_to_cart(self, item):
        name = item["name"]
        price = float(item["price"])
        if name in self.cart: 
            self.cart[name]["qty"] += 1
        else: 
            self.cart[name] = {"unit": price, "qty": 1, "item_data": item}
        self._sync_cart_tree()
        self._update_total()
    
    def cmd_add_to_cart_by_name(self, name: str):
        item = next((p for p in self.price_items if p["name"] == name), None)
        if item: 
            self.cmd_add_to_cart(item)
        else: 
            messagebox.showwarning("Prodotto non trovato", 
                                 f"Il prodotto '{name}' non è più nel listino.")

    def _sync_cart_tree(self):
        self.tree.delete(*self.tree.get_children())
        for name, data in self.cart.items():
            qty = data["qty"]
            subtotal = qty * data["unit"]
            self.tree.insert("", END, values=(name, int(qty), money(subtotal)))

    def _cart_lines(self):
        lines = []
        subtotal = 0.0
        for name, data in sorted(self.cart.items()):
            full_item = data.get("item_data")
            if not full_item:
                full_item = next((p for p in self.price_items if p["name"] == name), 
                                 {"name": name, "price": data["unit"]})

            qty, unit = data["qty"], data["unit"]
            line_total = qty * unit
            line_data = {"item": full_item, "qty": qty, "unit": unit, "subtotal": line_total}
            lines.append(line_data)
            subtotal += line_total
        return lines, subtotal
    
    def cmd_apply_promo(self):
        code = simpledialog.askstring("Codice Promo", "Inserisci codice promo:", parent=self)
        if not code:
            return
        promos = self.settings.get("promo_codes", {})
        promo = promos.get(code.upper())
        if not promo:
            messagebox.showerror("Errore", "Codice promo non valido.")
            return
        _, subtotal = self._cart_lines()
        try:
            if promo.get("type") == "percent":
                self.discount_amount = subtotal * (float(promo.get("value", 0)) / 100.0)
                desc = f"{promo.get('value')}%"
            else:
                self.discount_amount = float(promo.get("value", 0))
                desc = f"€ {promo.get('value')}"
            if self.discount_amount > subtotal:
                messagebox.showwarning("Attenzione", "Promo non applicabile (supera subtotale).")
                self.discount_amount = 0.0
                return
            self.promo_applied = code.upper()
            self.var_discount.set(f"{self.promo_applied} ({desc})")
            self._update_total()
            messagebox.showinfo("Successo", f"Promo '{code}' applicato: -{money(self.discount_amount)}")
        except Exception as e:
            messagebox.showerror("Errore", f"Errore applicazione promo: {e}")
    
    def cmd_apply_discount(self):
        if self.promo_applied:
            messagebox.showinfo("Info", "Sconto manuale non disponibile con promo attivo.")
            return
        discount_str = self.var_discount.get().strip().replace(',', '.')
        if not discount_str:
            self.discount_amount = 0.0
            self._update_total()
            return
            
        _, subtotal = self._cart_lines()
        try:
            if discount_str.endswith('%'):
                percentage = float(discount_str[:-1])
                self.discount_amount = subtotal * (percentage / 100.0)
            else:
                self.discount_amount = float(discount_str)
                
            if self.discount_amount > subtotal:
                messagebox.showwarning("Attenzione", 
                                     "Lo sconto non può superare il subtotale.")
                self.discount_amount = 0.0
                self.var_discount.set("")
        except ValueError:
            messagebox.showerror("Errore", 
                               "Valore sconto non valido. Usa un numero (es. 5) o una percentuale (es. 10%).")
            self.discount_amount = 0.0
            self.var_discount.set("")
        self._update_total()

    def _update_total(self):
        _, subtotal = self._cart_lines()
        final_total = subtotal - self.discount_amount
        self.final_total = final_total

        total_text = f"TOTALE: {money(final_total)}"
        if self.discount_amount > 0:
            total_text = f"Sconto: -{money(self.discount_amount)} | {total_text}"
        self.var_total.set(total_text)

        self._update_change()

    def _update_change(self, *args):
        try:
            received_str = self.var_received_amount.get().replace(",", ".")
            if not received_str:
                self.var_change.set(money(0))
                self.lbl_change.configure(bootstyle="secondary")
                return

            received = float(received_str)
            change = received - self.final_total
            self.var_change.set(money(change))
            self.lbl_change.configure(bootstyle="success" if change >= 0 else "danger")
        except (ValueError, TypeError):
            self.var_change.set(money(0))
            self.lbl_change.configure(bootstyle="secondary")

    def cmd_remove_selected(self):
        sel = self.tree.selection()
        if not sel: 
            return
        for s in sel:
            name = self.tree.item(s, "values")[0]
            if name in self.cart: 
                del self.cart[name]
        self._sync_cart_tree()
        self._update_total()

    def cmd_clear_cart(self):
        if self.cart and messagebox.askyesno("Conferma", "Sei sicuro di voler azzerare il carrello?"):
            self.cart.clear()
            self.discount_amount = 0.0
            self.promo_applied = None
            self.var_discount.set("")
            self.var_received_amount.set("")
            self._sync_cart_tree()
            self._update_total()

    def cmd_change_qty(self, delta: int):
        sel = self.tree.selection()
        if not sel: 
            return
        name = self.tree.item(sel[0], "values")[0]
        row = self.cart.get(name)
        if not row: 
            return
        row["qty"] = max(0, row["qty"] + delta)
        if row["qty"] == 0: 
            del self.cart[name]
        self._sync_cart_tree()
        self._update_total()

    def cmd_checkout(self):
        if not self.cart:
            messagebox.showinfo(APP_TITLE, "Il carrello è vuoto.")
            return
        
        lines, subtotal = self._cart_lines()
        final_total = subtotal - self.discount_amount
        PaymentMethodDialog(self, lines, subtotal, self.discount_amount, final_total)

    def finalize_sale_and_print(self, lines, total, payment_method, discount_amount):
        rid = self.current_receipt_id or next_receipt_id()
        self.current_receipt_id = rid
        table_number = self.var_table_number.get().strip()

        for line_data in lines:
            name, unit, qty, subtotal = line_data["item"]["name"], line_data["unit"], line_data["qty"], line_data["subtotal"]
            append_sale_line(rid, table_number, name, unit, qty, subtotal, payment_method)
        if discount_amount > 0:
            discount_name = f"PROMO: {self.promo_applied}" if self.promo_applied else "SCONTO"
            append_sale_line(rid, table_number, discount_name, -discount_amount, 1, -discount_amount, payment_method)

        self.print_receipt(rid, lines, total, discount_amount, table_number)

        self.cart.clear()
        self.discount_amount = 0.0
        self.promo_applied = None
        self.var_discount.set("")
        self.var_table_number.set("")
        self.var_received_amount.set("")
        self._sync_cart_tree()
        self._update_total()
        self._refresh_favorites_bar()
        self.current_receipt_id = None

    def cmd_print_tag(self):
        SelectTagToPrintWindow(self)
        
    def _execute_print_tag(self, tag_content: str, quantity: int):
        printers = self.settings.get("printers", [])
        if not printers:
            messagebox.showwarning("Nessuna Stampante", "Nessuna stampante configurata. Vai su Gestione > Gestione Stampanti.")
            return

        # Per la stampa manuale, usiamo la prima stampante configurata come default
        printer_config = printers[0]
        config = printer_config.get("config", {})
        printer_type = config.get("type", "standard")
        
        if printer_type == "standard":
            for i in range(quantity):
                now_str = datetime.now().strftime("%d/%m/%Y %H:%M")
                content = self._generate_ticket_text(tag_content, "", now_str, "", 1)
                tmp_path = WRITABLE_DIR / f"print_tag_{datetime.now().strftime('%H%M%S%f')}_{i}.txt"
                tmp_path.write_text(content, encoding="utf-8")
                self._print_file_to_system_printer(tmp_path)
            return

        if ESCPOS_AVAILABLE and printer_type in ["usb", "network"]:
            try:
                printer = None
                if printer_type == "usb": 
                    printer = Usb(int(config.get("usb_vendor_id","0"),16), int(config.get("usb_product_id","0"),16))
                elif printer_type == "network": 
                    printer = Network(host=config.get("network_ip", ""))
                
                for _ in range(quantity):
                    printer.set(align='left', bold=True, width=2, height=2)
                    printer.text(f"{tag_content}\n")
                    printer.set(align='left', bold=False, width=1, height=1)
                    printer.text(f"Ora: {datetime.now().strftime('%H:%M')}\n")
                    printer.cut()
                return
            except Exception as e:
                messagebox.showerror(APP_TITLE, f"Errore stampa termica manuale: {e}")

    def cmd_new_receipt(self):
        self.cmd_clear_cart()
        self.current_receipt_id = next_receipt_id()
        self.var_table_number.set("")
        messagebox.showinfo("Nuovo scontrino", f"Carrello azzerato.\nProssimo ID scontrino: {self.current_receipt_id}")

    def cmd_reset_daily_sales(self):
        if not self.check_password():
            return
        
        if messagebox.askyesno("Conferma Azzeramento", 
                               "ATTENZIONE: Stai per eliminare in modo permanente "
                               "tutte le vendite registrate oggi.\n\n"
                               "Sei assolutamente sicuro di voler procedere?"):
            
            sales_file = today_sales_path()
            if sales_file.exists():
                try:
                    sales_file.unlink()
                    messagebox.showinfo("Successo", "Le vendite giornaliere sono state azzerate.")
                except Exception as e:
                    messagebox.showerror("Errore", f"Impossibile eliminare il file delle vendite.\n{e}")
            else:
                messagebox.showinfo("Info", "Nessuna vendita registrata oggi. Nessuna azione eseguita.")

    def cmd_add_simple_product(self):
        if not self.check_password():
            return
        
        name = simpledialog.askstring("Aggiungi Prodotto", "Nome del nuovo prodotto:")
        if not name:
            return

        if any(p['name'].lower() == name.lower() for p in self.price_items):
            messagebox.showerror("Errore", "Un prodotto con questo nome esiste già.")
            return

        price = simpledialog.askfloat("Aggiungi Prodotto", f"Prezzo per '{name}':", minvalue=0.0)
        if price is None:
            return

        category = simpledialog.askstring("Aggiungi Prodotto", f"Categoria per '{name}':", initialvalue="Vari")
        if category is None:
            return
        
        new_product = {
            "name": name,
            "price": price,
            "category": category,
            "ticket_text": name.upper(),
            "button_color": "",
            "advanced_print": "[]"
        }
        
        self.price_items.append(new_product)
        self.save_price_list()
        
        self._update_categories_combo()
        self._apply_filter()
        messagebox.showinfo("Successo", f"Prodotto '{name}' aggiunto correttamente.")

    def check_password(self):
        pwd = self.settings.get("management_password")
        if pwd:
            entered = simpledialog.askstring("Password Richiesta", "Inserisci la password di gestione:", show='*')
            if entered != pwd:
                messagebox.showerror("Accesso Negato", "Password errata.")
                return False
        return True

    def load_price_list(self):
        if not PRODUCTS_FILE.exists():
            self.price_items = [
                {"name":"Panino salamella","price":5.0,"category":"Cucina", "ticket_text": "CUCINA", "button_color": "", "advanced_print": "[]"},
                {"name":"Patatine","price":3.0,"category":"Cucina", "ticket_text": "CUCINA", "button_color": "", "advanced_print": "[]"},
                {"name":"Birra media","price":5.0,"category":"Bar", "ticket_text": "BIRRA", "button_color": "", "advanced_print": "[]"},
                {"name":"Acqua","price":1.5,"category":"Bar", "ticket_text": "", "button_color": "", "advanced_print": "[]"}
            ]
            self.save_price_list()
        else:
            with PRODUCTS_FILE.open("r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                self.price_items = []
                for row in reader:
                    try:
                        row['price'] = float(row['price'])
                        row.setdefault('ticket_text', '')
                        row.setdefault('button_color', None)
                        row.setdefault('advanced_print', '[]')
                        self.price_items.append(row)
                    except (ValueError, KeyError): 
                        print(f"Riga ignorata in products.csv: {row}")
    
    def save_price_list(self):
        if not self.price_items: 
            return
        fieldnames = ["name", "price", "category", "ticket_text", "button_color", "advanced_print"]
        with PRODUCTS_FILE.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(self.price_items)

    def load_settings(self):
        if SETTINGS_FILE.exists():
            with SETTINGS_FILE.open("r", encoding="utf-8") as f: 
                self.settings = json.load(f)
        else: 
            self.settings = {}
        
        # --- IMPOSTAZIONI DI DEFAULT AGGIORNATE ---
        defaults = {
            "receipt_title": "Pro Loco — Scontrino non fiscale",
            "receipt_notes": ["Grazie e buona serata!"],
            "receipt_logo_base64": "",
            "management_password": None,
            "tag_templates": [
                {"title": "Talloncino Cucina", "text": "RITIRO CUCINA"}, 
                {"title": "Talloncino Bar", "text": "RITIRO BAR"}
            ],
            "printers": [ # NUOVA GESTIONE STAMPANTI
                {
                    "name": "Stampante Principale",
                    "is_summary_printer": True,
                    "departments": [], # Vuoto significa TUTTI i reparti
                    "config": {
                        "type": "standard",
                        "usb_vendor_id": "0x04b8", 
                        "usb_product_id": "0x0e28", 
                        "network_ip": "192.168.1.100"
                    }
                }
            ],
            "print_individual_tickets": True,
            "print_summary_ticket": True,
            "individual_ticket_mode": "per_unit", # NUOVO: per_unit o per_line
            "table_management_enabled": False,
            "receipt_font_size": 12,
            "receipt_font_family": "Arial",
            "receipt_use_bold_title": True,
            "receipt_use_logo": False,
            "receipt_logo_size": 100,
            "receipt_print_id": True, # NUOVO
            "receipt_print_date": True, # NUOVO
            "receipt_print_table": True, # NUOVO
            "promo_codes": {}
        }
        for key, value in defaults.items(): 
            self.settings.setdefault(key, value)
    
    def save_settings(self):
        with SETTINGS_FILE.open("w", encoding="utf-8") as f: 
            json.dump(self.settings, f, indent=2)
            
    def open_advanced_price_list_editor(self):
        if not self.check_password():
            return
        editor = AdvancedPriceListEditor(self)
        editor.wait_window()
        self._update_categories_combo()
        self._apply_filter()

    def edit_advanced_options(self):
        if not self.check_password(): 
            return
        EditAdvancedOptionsWindow(self)

    def open_receipt_editor(self):
        if not self.check_password(): 
            return
        AdvancedReceiptEditorWindow(self)

    def open_printer_management(self):
        if not self.check_password():
            return
        PrinterManagementWindow(self)

    def edit_tags_template(self):
        if not self.check_password(): 
            return
        EditTagsWindow(self)
        
    def edit_promo_codes(self):
        if not self.check_password():
            return
        PromoCodesEditor(self)
        
    def set_management_password(self):
        current_pwd = self.settings.get("management_password")
        if current_pwd and simpledialog.askstring("Password", "Inserisci password attuale:", show='*') != current_pwd:
            messagebox.showerror("Errore", "Password attuale errata.")
            return
        new_pwd = simpledialog.askstring("Nuova Password", 
                                       "Inserisci la nuova password (lascia vuoto per rimuovere):", show='*')
        if new_pwd is not None:
            self.settings["management_password"] = new_pwd if new_pwd else None
            self.save_settings()
            messagebox.showinfo("Successo", "Password aggiornata.")

    def import_price_list(self):
        if not self.check_password(): 
            return
        path = filedialog.askopenfilename(title="Seleziona file CSV", filetypes=[("CSV Files", "*.csv")])
        if not path: 
            return
        mode = simpledialog.askstring("Modalità", "Digita 'sostituisci' o 'aggiorna'.", 
                                    initialvalue="aggiorna")
        if mode not in ["sostituisci", "aggiorna"]: 
            return
        try:
            with open(path, 'r', encoding='utf-8') as f:
                reader = csv.reader(f)
                next(reader)
                new_items = []
                for row in reader:
                    if len(row) < 3: 
                        continue
                    new_items.append({
                        "name": row[0], 
                        "price": float(row[1]), 
                        "category": row[2], 
                        "ticket_text": row[3] if len(row) > 3 else row[0].upper(),
                        "button_color": "",
                        "advanced_print": "[]"
                    })
        except Exception as e: 
            messagebox.showerror("Errore", f"Impossibile leggere il file CSV.\n{e}")
            return
        if mode == "sostituisci": 
            self.price_items = new_items
        else:
            current = {p["name"]: p for p in self.price_items}
            for item in new_items: 
                current[item["name"]] = item
            self.price_items = list(current.values())
        self.price_items.sort(key=lambda x: x['name'])
        self._update_categories_combo()
        self._apply_filter()
        self.save_price_list()
        messagebox.showinfo("Successo", f"Listino importato in modalità '{mode}'.")
    
    def _update_categories_combo(self):
        cats = sorted({str(i.get("category","")) for i in self.price_items if i.get("category","")})
        self.cat_combo['values'] = ["Tutte le categorie"] + cats

    def show_daily_report(self):
        rows, count, revenue = aggregate_today_sales()
        txt = [f"Report vendite oggi ({datetime.now().strftime('%d/%m/%Y')}):\n"]
        txt.append("{:<25} {:<5} {:<12}".format("Prodotto", "Qtà", "Incasso"))
        txt.append("-" * 45)
        for name, qty, rev in rows: 
            txt.append("{:<25} {:<5} {:<12}".format(name, qty, money(rev)))
        txt.append("-" * 45)
        txt.append(f"\nTotale scontrini: {count}")
        txt.append(f"Totale incasso: {money(revenue)}")
        ReportWindow(self, "Report Giornaliero", "\n".join(txt))

    def show_sales_history(self): 
        SalesHistoryWindow(self)

    def _get_top_products(self, limit=5):
        summary: Dict[str, int] = {}
        if not SALES_DIR.exists(): 
            return []
        for f in SALES_DIR.glob("*.csv"):
            try:
                with f.open("r", encoding="utf-8") as fo:
                    for row in csv.DictReader(fo): 
                        summary[row.get("item","")] = summary.get(row.get("item",""), 0) + int(float(row.get("qty", "0") or 0))
            except Exception as e: 
                print(f"Errore lettura {f.name}: {e}")
        return [name for name, qty in sorted(summary.items(), key=lambda x: x[1], reverse=True)[:limit]]

    def _refresh_favorites_bar(self):
        for w in self.favorites_bar.winfo_children():
            if isinstance(w, ttk.Button): 
                w.destroy()
        
        for name in self._get_top_products():
            ttk.Button(self.favorites_bar, text=name, bootstyle="light-outline", 
                      command=lambda n=name: self.cmd_add_to_cart_by_name(n)).pack(side=LEFT, padx=3, ipady=4)

    def run_backup(self):
        today = datetime.now().strftime("%Y-%m-%d")
        if any(BACKUP_DIR.glob(f"backup-{today}-*.zip")): 
            return
        try: 
            shutil.make_archive(str(BACKUP_DIR / f"backup-{today}-{datetime.now().strftime('%H%M%S')}"), 'zip', DATA_DIR)
        except Exception as e: 
            print(f"Errore backup: {e}")

    def show_quick_help(self):
        messagebox.showinfo("Guida rapida",
            "1. Aggiungi prodotti al carrello cliccando sui pulsanti colorati.\n"
            "2. Ogni categoria ha un colore, ma ogni prodotto può avere un colore personalizzato.\n"
            "3. Se abilitato, inserisci il numero del tavolo.\n"
            "4. Clicca 'Paga e Stampa' per finalizzare la vendita.\n"
            "5. La stampa del riepilogo e dei foglietti singoli avverrà automaticamente sulle stampanti configurate.\n"
            "6. Gestisci listino, opzioni di stampa e stampanti dal menu 'Gestione'.\n"
            "7. L'interfaccia è ottimizzata per dispositivi touch.")
    
    def _generate_summary_text(self, receipt_id, lines, total, discount_amount, table_number):
        width = 48
        now_str = datetime.now().strftime("%d/%m/%Y %H:%M")
        output = []
        
        title = self.settings.get("receipt_title", "")
        output.append(title.center(width))
        output.append("=" * width)
        
        header_l = []
        if self.settings.get("receipt_print_id", True):
            header_l.append(f"ID: {receipt_id}")
        if table_number and self.settings.get("receipt_print_table", True):
            header_l.append(f"Tavolo: {table_number}")
        if header_l:
            output.append(" ".join(header_l).ljust(width))
        
        if self.settings.get("receipt_print_date", True):
            output.append(f"Data: {now_str}".ljust(width))
        output.append("-" * width)

        for line in lines:
            name, qty, unit, subtotal = line["item"]["name"], line["qty"], line["unit"], line["subtotal"]
            output.append(name.ljust(width))
            line1 = f"  {int(qty)} x {money(unit)}"
            line2 = f"{money(subtotal)}"
            output.append((line1 + " = " + line2).ljust(width))
        
        output.append("-" * width)
        
        if discount_amount > 0:
            subtotal_calc = total + discount_amount
            sub_label, sub_value = "Subtotale:", money(subtotal_calc)
            output.append(f"{sub_label} {sub_value}".ljust(width))
            disc_label, disc_value = "Sconto:", f"-{money(discount_amount)}"
            output.append(f"{disc_label} {disc_value}".ljust(width))
        
        total_label, total_value = "TOTALE:", money(total)
        output.append(f"{total_label} {total_value}".ljust(width))
        
        notes = self.settings.get("receipt_notes", [])
        if notes:
            output.append("=" * width)
            output.extend(note.center(width) for note in notes)
        
        return "\n".join(output)

    def _generate_ticket_text(self, text_to_print, receipt_id, now_str, table_number, qty):
        width = 48
        output = []
        output.append("\n\n")
        output.append("=" * width)
        
        ticket_mode = self.settings.get("individual_ticket_mode", "per_unit")
        if ticket_mode == "per_line" and qty > 1:
            line_text = f"(x{qty}) {text_to_print}"
        else:
            line_text = text_to_print
        
        output.append(line_text.ljust(width))
        
        if table_number: output.append(f"Tavolo: {table_number}".ljust(width))
        if receipt_id: output.append(f"ID: {receipt_id} Ora: {now_str[11:]}".ljust(width))
        else: output.append(f"Ora: {now_str[11:]}".ljust(width))
        output.append("=" * width)
        return "\n".join(output)
    
    def _print_file_to_system_printer(self, file_path: Path):
        # --- CORREZIONE QUI --- Funzione resa più robusta e veloce
        try:
            if platform.system() == "Windows":
                # Usiamo 'write.exe' (WordPad) che è un comando bloccante
                # e gestisce meglio la stampa rispetto a 'notepad' o 'os.startfile'
                process = subprocess.Popen(['write.exe', '/p', str(file_path)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                process.wait(timeout=10) # Aspetta al massimo 10 secondi
            else:  # macOS / Linux
                subprocess.run(["lp", str(file_path)], check=True, capture_output=True, text=True)

        except FileNotFoundError:
            messagebox.showerror("Errore di Stampa", "Comando di stampa ('lp' o 'write.exe') non trovato nel sistema.")
        except subprocess.TimeoutExpired:
            messagebox.showwarning("Avviso Stampa", "Il processo di stampa ha impiegato troppo tempo a rispondere. Potrebbe essere necessario controllare la coda di stampa.")
        except subprocess.CalledProcessError as e:
            messagebox.showerror("Errore di Stampa", f"Il comando di stampa ha restituito un errore.\n\nDettagli: {e.stderr}")
        except Exception as e:
            messagebox.showerror("Errore di Stampa", f"Impossibile inviare il file alla stampante di sistema.\n\nErrore: {e}")
        finally:
            # Diamo un brevissimo istante allo spooler prima di cancellare il file
            time.sleep(0.2)
            try:
                if file_path.exists():
                    file_path.unlink()
            except Exception as e:
                print(f"Errore durante l'eliminazione del file temporaneo {file_path}: {e}")

    def get_printer_instance(self, printer_config):
        """Crea e restituisce un'istanza di stampante ESC/POS."""
        config = printer_config.get("config", {})
        printer_type = config.get("type")
        if ESCPOS_AVAILABLE and printer_type in ["usb", "network"]:
            try:
                if printer_type == "usb":
                    return Usb(int(config.get("usb_vendor_id", "0"), 16), int(config.get("usb_product_id", "0"), 16))
                elif printer_type == "network":
                    return Network(host=config.get("network_ip", ""))
            except Exception as e:
                messagebox.showerror(f"Errore Stampante '{printer_config.get('name')}'", f"Impossibile connettersi: {e}")
        return None

    def print_receipt(self, receipt_id, lines, total, discount_amount, table_number):
        printers = self.settings.get("printers", [])
        if not printers:
            messagebox.showwarning("Stampa non configurata", "Nessuna stampante configurata. Vai su Gestione > Gestione Stampanti.")
            return

        now_str = datetime.now().strftime("%d/%m/%Y %H:%M")
        
        # 1. Stampa scontrino riepilogativo
        summary_printer_config = next((p for p in printers if p.get("is_summary_printer")), None)
        if self.settings.get("print_summary_ticket", True) and summary_printer_config:
            config = summary_printer_config.get("config", {})
            if config.get("type") == "standard":
                summary_content = self._generate_summary_text(receipt_id, lines, total, discount_amount, table_number)
                summary_path = WRITABLE_DIR / f"print_summary_{datetime.now().strftime('%H%M%S%f')}.txt"
                summary_path.write_text(summary_content, encoding="utf-8")
                self._print_file_to_system_printer(summary_path)
            else: # USB/Network
                printer = self.get_printer_instance(summary_printer_config)
                if printer:
                    summary_text = self._generate_summary_text(receipt_id, lines, total, discount_amount, table_number)
                    printer.text(summary_text + "\n\n")
                    printer.cut()

        # 2. Raggruppa gli articoli per stampante di destinazione
        jobs: Dict[str, List[Dict]] = {}
        for line in lines:
            category = line["item"].get("category", "Vari")
            target_printer = None
            for p in printers:
                # Se la lista dei dipartimenti è vuota, la stampante è generica per tutti
                if not p.get("departments") or category in p.get("departments", []):
                    target_printer = p
                    break # Usa la prima stampante che corrisponde
            
            if target_printer:
                p_name = target_printer["name"]
                if p_name not in jobs:
                    jobs[p_name] = []
                jobs[p_name].append(line)
        
        # 3. Esegui i lavori di stampa per comande e stampe extra
        ticket_counter = 0
        ticket_mode = self.settings.get("individual_ticket_mode", "per_unit")

        for printer_name, printer_lines in jobs.items():
            printer_config = next((p for p in printers if p["name"] == printer_name), None)
            if not printer_config: continue

            config = printer_config.get("config", {})
            printer_type = config.get("type", "standard")
            
            # Connessione a stampante termica (una volta per gruppo)
            escpos_printer = self.get_printer_instance(printer_config) if printer_type != "standard" else None

            for line in printer_lines:
                qty = int(line["qty"])
                
                # Stampa foglietti/comande
                if self.settings.get("print_individual_tickets", True):
                    ticket_text = line["item"].get("ticket_text", "").strip() or line["item"]["name"]
                    
                    if ticket_mode == "per_unit":
                        num_tickets = qty
                        qty_per_ticket = 1
                    else: # per_line
                        num_tickets = 1
                        qty_per_ticket = qty

                    for _ in range(num_tickets):
                        content = self._generate_ticket_text(ticket_text, receipt_id, now_str, table_number, qty_per_ticket)
                        if escpos_printer:
                            escpos_printer.text(content)
                            escpos_printer.cut()
                        else:
                            path = WRITABLE_DIR / f"print_ticket_{datetime.now().strftime('%H%M%S%f')}_{ticket_counter}.txt"
                            path.write_text(content, encoding="utf-8")
                            self._print_file_to_system_printer(path)
                            ticket_counter += 1

                # Stampa extra (CORREZIONE: Funziona anche con ESC/POS)
                try:
                    advanced_rules = json.loads(line["item"].get("advanced_print", "[]"))
                    for _ in range(qty):
                        for rule in advanced_rules:
                            text, copies = rule.get("text", "EXTRA"), rule.get("copies", 1)
                            for _ in range(copies):
                                content = self._generate_ticket_text(text, receipt_id, now_str, table_number, 1)
                                if escpos_printer:
                                    escpos_printer.text(content)
                                    escpos_printer.cut()
                                else:
                                    path = WRITABLE_DIR / f"print_ticket_{datetime.now().strftime('%H%M%S%f')}_{ticket_counter}.txt"
                                    path.write_text(content, encoding="utf-8")
                                    self._print_file_to_system_printer(path)
                                    ticket_counter += 1
                except (json.JSONDecodeError, TypeError):
                    pass
        
        messagebox.showinfo("Successo", "Ordine inviato in stampa.")

# --- Finestre secondarie (invariate) ---

class PaymentMethodDialog(ttk.Toplevel):
    def __init__(self, master, lines, subtotal, discount, total):
        super().__init__(master)
        self.master = master
        self.lines, self.total, self.discount = lines, total, discount
        self.title("Metodo di Pagamento")
        self.geometry("450x250") 
        self.resizable(False, False)
        self.transient(master)
        self.grab_set()
        
        frame = ttk.Frame(self, padding=25) 
        frame.pack(fill=BOTH, expand=True)
        
        ttk.Label(frame, text="Scegli il metodo di pagamento", font=("Arial", 14, "bold")).pack(pady=(0, 10))
        ttk.Label(frame, text=f"TOTALE: {money(self.total)}", font=("Arial", 22, "bold")).pack(pady=(5, 25))
        
        buttons_frame = ttk.Frame(frame)
        buttons_frame.pack(fill=X) 
        
        btn_contanti = ttk.Button(buttons_frame, text="CONTANTI", bootstyle="success", command=lambda: self.finalize("Contanti"))
        btn_contanti.pack(side=LEFT, expand=True, fill=X, padx=(0,10), ipady=20)
        
        btn_pos = ttk.Button(buttons_frame, text="CARTA/POS", bootstyle="info", command=lambda: self.finalize("Carta/POS"))
        btn_pos.pack(side=RIGHT, expand=True, fill=X, padx=(10,0), ipady=20)
        
        btn_contanti.focus()
        self.bind("<Return>", lambda e: self.finalize("Contanti"))
        
    def finalize(self, method):
        self.master.finalize_sale_and_print(self.lines, self.total, method, self.discount)
        self.destroy()

class AdvancedReceiptEditorWindow(ttk.Toplevel):
    def __init__(self, master):
        super().__init__(master)
        self.master = master
        self.title("Editor Scontrini Avanzato")
        self.geometry("1200x800")
        self.transient(master)
        self.grab_set()
        
        self.after_id = None
        
        main_pane = ttk.PanedWindow(self, orient=HORIZONTAL)
        main_pane.pack(fill=BOTH, expand=True, padx=10, pady=10)
        
        left_frame = ttk.Frame(main_pane)
        main_pane.add(left_frame, weight=1)
        
        right_frame = ttk.Frame(main_pane)
        main_pane.add(right_frame, weight=1)
        
        notebook = ttk.Notebook(left_frame, padding=10)
        notebook.pack(fill=BOTH, expand=True)
        
        templates_tab = ttk.Frame(notebook, padding=15)
        notebook.add(templates_tab, text="Template")
        ttk.Label(templates_tab, text="Template Predefiniti:", font=("Arial", 12, "bold")).pack(anchor="w", pady=(0,10))
        templates_frame = ttk.Frame(templates_tab)
        templates_frame.pack(fill=X, pady=(0,15))
        
        self.templates = {
            "Classico": {"receipt_title": "Pro Loco — Scontrino non fiscale", "receipt_font_family": "Courier New", "receipt_font_size": 12, "receipt_text_align": "left", "receipt_use_bold_title": True, "receipt_use_italic_title": False, "receipt_use_underline_title": False, "receipt_logo_size": 100, "receipt_notes": ["Grazie e buona serata!"]},
            "Moderno": {"receipt_title": "EASY VENDITE", "receipt_font_family": "Helvetica", "receipt_font_size": 14, "receipt_text_align": "left", "receipt_use_bold_title": True, "receipt_use_italic_title": True, "receipt_use_underline_title": False, "receipt_logo_size": 120, "receipt_notes": ["Grazie per la visita!", "Seguici sui social!"]},
            "Elegante": {"receipt_title": "Ristorante & Bar", "receipt_font_family": "Times New Roman", "receipt_font_size": 13, "receipt_text_align": "left", "receipt_use_bold_title": True, "receipt_use_italic_title": False, "receipt_use_underline_title": True, "receipt_logo_size": 90, "receipt_notes": ["Arrivederci e grazie", "www.nostrosito.it"]},
            "Minimalista": {"receipt_title": "SCONTRINO", "receipt_font_family": "Arial", "receipt_font_size": 11, "receipt_text_align": "left", "receipt_use_bold_title": False, "receipt_use_italic_title": False, "receipt_use_underline_title": False, "receipt_logo_size": 80, "receipt_notes": ["Grazie"]}
        }
        
        for name in self.templates:
            ttk.Button(templates_frame, text=name, command=lambda t=name: self.apply_template(t), bootstyle="outline").pack(side=LEFT, padx=5, ipady=8)
        
        header_tab = ttk.Frame(notebook, padding=15)
        notebook.add(header_tab, text="Intestazione")
        
        ttk.Label(header_tab, text="Intestazione Scontrino:", font=("Arial", 12, "bold")).pack(anchor="w", pady=(0,5))
        self.var_title = ttk.StringVar(value=master.settings.get("receipt_title", ""))
        self.var_title.trace_add("write", self.on_setting_change)
        ttk.Entry(header_tab, textvariable=self.var_title, font=("Arial", 11)).pack(fill=X, pady=(0,15), ipady=5)
        
        format_frame = ttk.LabelFrame(header_tab, text="Formattazione Intestazione", padding=10)
        format_frame.pack(fill=X, pady=10)
        
        self.var_bold_title = ttk.BooleanVar(value=master.settings.get("receipt_use_bold_title", True))
        self.var_italic_title = ttk.BooleanVar(value=master.settings.get("receipt_use_italic_title", False))
        self.var_underline_title = ttk.BooleanVar(value=master.settings.get("receipt_use_underline_title", False))
        
        for var, text in [(self.var_bold_title, "Grassetto"), (self.var_italic_title, "Corsivo"), (self.var_underline_title, "Sottolineato")]:
            var.trace_add("write", self.on_setting_change)
            ttk.Checkbutton(format_frame, variable=var, text=text).pack(side=LEFT, padx=10)
        
        logo_tab = ttk.Frame(notebook, padding=15)
        notebook.add(logo_tab, text="Logo")
        logo_frame = ttk.LabelFrame(logo_tab, text="Logo Scontrino", padding=15)
        logo_frame.pack(fill=X, pady=10)
        
        self.var_use_logo = ttk.BooleanVar(value=master.settings.get("receipt_use_logo", False))
        self.var_use_logo.trace_add("write", self.on_setting_change)
        ttk.Checkbutton(logo_frame, variable=self.var_use_logo, text="Utilizza logo sullo scontrino").pack(anchor="w", pady=5)
        
        logo_btn_frame = ttk.Frame(logo_frame)
        logo_btn_frame.pack(fill=X, pady=5)
        ttk.Button(logo_btn_frame, text="Seleziona Logo", command=self.select_logo, bootstyle="primary").pack(side=LEFT, padx=(0,10))
        ttk.Button(logo_btn_frame, text="Rimuovi Logo", command=self.remove_logo, bootstyle="danger-outline").pack(side=LEFT)
        
        ttk.Label(logo_frame, text="Dimensione Logo (pixel):").pack(anchor="w", pady=(15,5))
        self.var_logo_size = ttk.IntVar(value=master.settings.get("receipt_logo_size", 100))
        logo_size_frame = ttk.Frame(logo_frame)
        logo_size_frame.pack(fill=X, pady=5)
        ttk.Scale(logo_size_frame, from_=50, to=200, orient="horizontal", variable=self.var_logo_size, command=self.on_setting_change).pack(fill=X, pady=(0,5))
        self.logo_size_label = ttk.Label(logo_size_frame)
        self.logo_size_label.pack(anchor="w")
        
        self.logo_preview_frame = ttk.Frame(logo_frame, height=110)
        self.logo_preview_frame.pack(fill=X, pady=15, anchor="center")
        self.logo_preview_frame.pack_propagate(False)

        format_tab = ttk.Frame(notebook, padding=15)
        notebook.add(format_tab, text="Formato")
        
        ttk.Label(format_tab, text="Font Family:", font=("Arial", 12, "bold")).pack(anchor="w", pady=(0,5))
        self.var_font_family = ttk.StringVar(value=master.settings.get("receipt_font_family", "Arial"))
        font_combo = ttk.Combobox(format_tab, textvariable=self.var_font_family, values=["Arial", "Times New Roman", "Courier New", "Helvetica", "Georgia"], state="readonly")
        font_combo.pack(fill=X, pady=(0,15), ipady=5)
        self.var_font_family.trace_add("write", self.on_setting_change)
        
        ttk.Label(format_tab, text="Dimensione Font:", font=("Arial", 12, "bold")).pack(anchor="w", pady=(0,5))
        self.var_font_size = ttk.IntVar(value=master.settings.get("receipt_font_size", 12))
        ttk.Scale(format_tab, from_=8, to=20, orient="horizontal", variable=self.var_font_size, command=self.on_setting_change).pack(fill=X, pady=(0,5))
        self.font_size_label = ttk.Label(format_tab)
        self.font_size_label.pack(anchor="w", pady=(0,15))
        
        ttk.Label(format_tab, text="Allineamento Titolo e Note:", font=("Arial", 12, "bold")).pack(anchor="w", pady=(0,5))
        self.var_text_align = ttk.StringVar(value=master.settings.get("receipt_text_align", "center"))
        align_frame = ttk.Frame(format_tab)
        align_frame.pack(fill=X, pady=(0,15))
        for align in [("Sinistra", "left"), ("Centro", "center"), ("Destra", "right")]:
            ttk.Radiobutton(align_frame, text=align[0], value=align[1], variable=self.var_text_align).pack(side=LEFT, padx=10)
        self.var_text_align.trace_add("write", self.on_setting_change)

        content_tab = ttk.Frame(notebook, padding=15)
        notebook.add(content_tab, text="Contenuto e Note")
        
        content_frame = ttk.LabelFrame(content_tab, text="Elementi da Stampare (su scontrino riepilogativo)", padding=10)
        content_frame.pack(fill=X, pady=10)

        self.var_print_id = ttk.BooleanVar(value=master.settings.get("receipt_print_id", True))
        self.var_print_date = ttk.BooleanVar(value=master.settings.get("receipt_print_date", True))
        self.var_print_table = ttk.BooleanVar(value=master.settings.get("receipt_print_table", True))

        for var, text in [(self.var_print_id, "ID Scontrino"), (self.var_print_date, "Data e Ora"), (self.var_print_table, "Numero Tavolo")]:
            var.trace_add("write", self.on_setting_change)
            ttk.Checkbutton(content_frame, variable=var, text=text).pack(anchor='w', padx=10)

        ttk.Label(content_tab, text="Note finali scontrino (una per riga):", font=("Arial", 12, "bold")).pack(anchor="w", pady=(15,10))
        self.txt_notes = tk.Text(content_tab, height=4, wrap="word", relief="solid", borderwidth=1, font=("Arial", 11))
        self.txt_notes.pack(fill=BOTH, expand=True, pady=(0,15))
        self.txt_notes.insert("1.0", "\n".join(master.settings.get("receipt_notes", [])))
        self.txt_notes.bind("<KeyRelease>", self.on_setting_change)
        
        preview_frame = ttk.LabelFrame(right_frame, text="Anteprima Scontrino", padding=15)
        preview_frame.pack(fill=BOTH, expand=True)
        ttk.Button(preview_frame, text="Test Stampa", command=self.test_print, bootstyle="warning").pack(anchor="w", pady=(0,10))
        
        preview_text_frame = ttk.Frame(preview_frame)
        preview_text_frame.pack(fill=BOTH, expand=True)
        self.preview_text = tk.Text(preview_text_frame, wrap="none", state="disabled", bg="white", relief="solid", borderwidth=1, font=("Courier New", 10))
        self.preview_text.pack(side=LEFT, fill=BOTH, expand=True)
        preview_scrollbar = ttk.Scrollbar(preview_text_frame, orient="vertical", command=self.preview_text.yview)
        preview_scrollbar.pack(side=RIGHT, fill=Y)
        self.preview_text.configure(yscrollcommand=preview_scrollbar.set)
        
        btn_frame = ttk.Frame(self)
        btn_frame.pack(fill=X, padx=20, pady=15)
        ttk.Button(btn_frame, text="Salva Modifiche", command=self.save_changes, bootstyle="success", width=20).pack(side=RIGHT, padx=(10,0), ipady=12)
        ttk.Button(btn_frame, text="Annulla", command=self.destroy, bootstyle="secondary", width=15).pack(side=RIGHT, ipady=12)
        
        self.update_preview()
    
    def apply_template(self, template_name):
        template = self.templates[template_name]
        self.var_title.set(template["receipt_title"])
        self.var_font_family.set(template["receipt_font_family"])
        self.var_font_size.set(template["receipt_font_size"])
        self.var_text_align.set(template["receipt_text_align"])
        self.var_bold_title.set(template["receipt_use_bold_title"])
        self.var_italic_title.set(template["receipt_use_italic_title"])
        self.var_underline_title.set(template["receipt_use_underline_title"])
        self.var_logo_size.set(template["receipt_logo_size"])
        self.txt_notes.delete("1.0", "end")
        self.txt_notes.insert("1.0", "\n".join(template["receipt_notes"]))
        self.update_preview()

    def on_setting_change(self, *args):
        if self.after_id: self.after_cancel(self.after_id)
        self.after_id = self.after(100, self.update_preview)
    
    def select_logo(self):
        path = filedialog.askopenfilename(title="Seleziona Logo", filetypes=[("Immagini", "*.png *.jpg *.jpeg")])
        if path:
            try:
                base64_logo = load_image_as_base64(path)
                if base64_logo:
                    self.master.settings["receipt_logo_base64"] = base64_logo
                    self.var_use_logo.set(True)
                    messagebox.showinfo("Successo", "Logo caricato!")
                else: messagebox.showerror("Errore", "Impossibile caricare l'immagine.")
            except Exception as e: messagebox.showerror("Errore", f"Errore caricamento logo: {e}")
        self.update_preview()

    def remove_logo(self):
        self.master.settings["receipt_logo_base64"] = ""
        self.var_use_logo.set(False)
        self.update_preview()
        messagebox.showinfo("Rimosso", "Logo rimosso.")

    def update_logo_preview(self):
        for widget in self.logo_preview_frame.winfo_children(): widget.destroy()
        logo_base64 = self.master.settings.get("receipt_logo_base64", "")
        if logo_base64 and self.var_use_logo.get():
            try:
                logo_img = base64_to_image(logo_base64)
                logo_img.thumbnail((100, 100))
                photo = ImageTk.PhotoImage(logo_img)
                label = ttk.Label(self.logo_preview_frame, image=photo)
                label.image = photo
                label.pack()
            except Exception:
                 ttk.Label(self.logo_preview_frame, text="Errore logo", bootstyle="danger").pack()
        else:
            ttk.Label(self.logo_preview_frame, text="Nessun logo", bootstyle="secondary").pack()

    def update_preview(self):
        self.after_id = None
        self.font_size_label.config(text=f"Dimensione: {self.var_font_size.get()}pt")
        self.logo_size_label.config(text=f"Dimensione: {self.var_logo_size.get()}px")
        self.update_logo_preview()

        self.preview_text.config(state="normal")
        self.preview_text.delete("1.0", "end")
        
        font_family, size = self.var_font_family.get(), self.var_font_size.get()
        title_font = font.Font(family=font_family, size=size + 2, weight="bold" if self.var_bold_title.get() else "normal", slant="italic" if self.var_italic_title.get() else "roman", underline=self.var_underline_title.get())
        normal_font = font.Font(family=font_family, size=size)
        total_font = font.Font(family=font_family, size=size + 4, weight="bold")

        tags = {
            "title": {"font": title_font, "justify": self.var_text_align.get()},
            "normal": {"font": normal_font, "justify": "left"},
            "total": {"font": total_font, "justify": "right"},
            "logo": {"justify": "center", "foreground": "blue"},
            "center": {"font": normal_font, "justify": self.var_text_align.get()}
        }
        for tag, conf in tags.items(): self.preview_text.tag_configure(tag, **conf)

        width = 42
        content = []
        if self.var_use_logo.get() and self.master.settings.get("receipt_logo_base64"):
            content.append(("[LOGO]".center(width), "logo"))
        content.append((self.var_title.get(), "title"))
        content.append(("=" * width, "center"))
        header_line = []
        if self.var_print_id.get(): header_line.append("ID: TEST-001")
        if self.var_print_date.get(): header_line.append("Data: gg/mm/aaaa")
        content.append((" ".join(header_line), "normal"))

        content.append(("-" * width, "center"))
        content.append(("Articolo Prova 1", "normal"))
        content.append(("  1 x € 5,00" + "€ 5,00".rjust(width - 12), "normal"))
        content.append(("Articolo Prova 2", "normal"))
        content.append(("  2 x € 4,00" + "€ 8,00".rjust(width - 12), "normal"))
        content.append(("-" * width, "center"))
        content.append(("Subtotale:" + "€ 13,00".rjust(width - 10), "normal"))
        content.append(("Sconto:" + "-€ 1,30".rjust(width - 7), "normal"))
        content.append(("TOTALE:" + "€ 11,70".rjust(width - 7), "total"))
        notes = self.txt_notes.get("1.0", "end-1c").strip().split("\n")
        if any(n for n in notes):
            content.append(("=" * width, "center"))
            content.extend([(n, "center") for n in notes if n])

        for line, tag in content:
            self.preview_text.insert("end", line + "\n", (tag,))
        
        self.preview_text.config(state="disabled")

    def test_print(self):
        current_settings = dict(self.master.settings)
        self.save_current_to_settings()
        try:
            self.master.print_receipt("TEST-001", [{"item": {"name": "Panino Test", "category":"Cucina", "ticket_text": "CUCINA"}, "qty": 1, "unit": 5.0, "subtotal": 5.0}], 5.0, 0.0, "Tav. TEST")
        finally:
            self.master.settings = current_settings

    def save_current_to_settings(self):
        self.master.settings.update({
            "receipt_title": self.var_title.get(), "receipt_font_family": self.var_font_family.get(),
            "receipt_font_size": self.var_font_size.get(), "receipt_text_align": self.var_text_align.get(),
            "receipt_use_bold_title": self.var_bold_title.get(), "receipt_use_italic_title": self.var_italic_title.get(),
            "receipt_use_underline_title": self.var_underline_title.get(), "receipt_use_logo": self.var_use_logo.get(),
            "receipt_logo_size": self.var_logo_size.get(),
            "receipt_print_id": self.var_print_id.get(),
            "receipt_print_date": self.var_print_date.get(),
            "receipt_print_table": self.var_print_table.get(),
            "receipt_notes": [ln.strip() for ln in self.txt_notes.get("1.0", "end-1c").split("\n") if ln.strip()]
        })

    def save_changes(self):
        self.save_current_to_settings()
        self.master.save_settings()
        messagebox.showinfo("Successo", "Impostazioni scontrino salvate!")
        self.destroy()

class PromoCodesEditor(ttk.Toplevel):
    def __init__(self, master):
        super().__init__(master)
        self.master = master
        self.title("Gestisci Codici Promo")
        self.geometry("700x500")
        self.transient(master)
        self.grab_set()

        self.current_promos = dict(master.settings.get("promo_codes", {}))

        frame = ttk.Frame(self, padding=20)
        frame.pack(fill=BOTH, expand=True)
        frame.rowconfigure(1, weight=1)
        frame.columnconfigure(0, weight=1)

        btn_frame = ttk.Frame(frame)
        btn_frame.grid(row=0, column=0, sticky="ew", pady=(0, 15))
        ttk.Button(btn_frame, text="Aggiungi Promo", command=self.add_promo, bootstyle="success").pack(side=LEFT, padx=5, ipady=8)
        ttk.Button(btn_frame, text="Modifica Selezionato", command=self.edit_promo, bootstyle="info").pack(side=LEFT, padx=5, ipady=8)
        ttk.Button(btn_frame, text="Rimuovi Selezionato", command=self.remove_promo, bootstyle="danger").pack(side=LEFT, padx=5, ipady=8)

        tree_frame = ttk.Frame(frame)
        tree_frame.grid(row=1, column=0, sticky="nsew")
        tree_frame.rowconfigure(0, weight=1)
        tree_frame.columnconfigure(0, weight=1)

        cols = ("code", "type", "value", "desc")
        self.tree = ttk.Treeview(tree_frame, columns=cols, show="headings")
        self.tree.grid(row=0, column=0, sticky="nsew")

        for col, text, width in [("code", "Codice", 150), ("type", "Tipo", 100), ("value", "Valore", 100), ("desc", "Descrizione", 250)]:
            self.tree.heading(col, text=text)
            self.tree.column(col, width=width, anchor='w' if col != 'value' else 'e')

        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        vsb.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=vsb.set)

        bottom_frame = ttk.Frame(frame)
        bottom_frame.grid(row=2, column=0, sticky="e", pady=(15, 0))
        ttk.Button(bottom_frame, text="Salva e Chiudi", command=self.save_and_close, bootstyle="primary").pack(side=LEFT, padx=5, ipady=10)
        ttk.Button(bottom_frame, text="Annulla", command=self.destroy, bootstyle="secondary").pack(side=LEFT, ipady=10)

        self.populate_tree()

    def populate_tree(self):
        self.tree.delete(*self.tree.get_children())
        for code, promo in sorted(self.current_promos.items()):
            self.tree.insert("", "end", values=(code, promo.get("type", ""), promo.get("value", 0), promo.get("desc", "")))

    def add_promo(self):
        code = simpledialog.askstring("Nuovo Promo", "Codice promo (es. SALE10):", parent=self)
        if not code: return
        code = code.upper().strip()
        if code in self.current_promos:
            messagebox.showerror("Errore", "Codice già esistente.", parent=self)
            return

        ptype = simpledialog.askstring("Tipo", "Tipo: 'percent' o 'fixed':", initialvalue="percent", parent=self)
        if ptype not in ["percent", "fixed"]: return

        value = simpledialog.askfloat("Valore", f"Valore {'%' if ptype=='percent' else '€'}:", minvalue=0.01, parent=self)
        if value is None: return

        desc = simpledialog.askstring("Descrizione", "Descrizione opzionale:", parent=self) or ""

        self.current_promos[code] = {"type": ptype, "value": value, "desc": desc}
        self.populate_tree()

    def edit_promo(self):
        sel = self.tree.selection()
        if not sel: return
        item = self.tree.item(sel[0])
        code = item["values"][0]
        
        self.remove_promo(confirm=False)
        self.add_promo()

    def remove_promo(self, confirm=True):
        sel = self.tree.selection()
        if not sel: return
        code = self.tree.item(sel[0])["values"][0]
        
        if confirm and not messagebox.askyesno("Conferma", f"Rimuovere promo '{code}'?", parent=self):
            return
            
        del self.current_promos[code]
        self.populate_tree()

    def save_and_close(self):
        self.master.settings["promo_codes"] = self.current_promos
        self.master.save_settings()
        messagebox.showinfo("Successo", "Codici promo salvati.", parent=self.master)
        self.destroy()

class SalesHistoryWindow(ttk.Toplevel):
    def __init__(self, master):
        super().__init__(master)
        self.title("Storico Vendite")
        self.geometry("1000x700")
        
        self.all_sales = self._load_all_sales()
        
        filter_frame = ttk.Frame(self, padding=15)
        filter_frame.pack(fill=X)
        
        self.vars = {key: ttk.StringVar() for key in ["date", "prod", "receipt", "table"]}
        
        row1 = ttk.Frame(filter_frame)
        row1.pack(fill=X, pady=5)
        
        for i, (key, label, width) in enumerate([("date", "Data:", 15), ("prod", "Prodotto:", 20), ("receipt", "Scontrino:", 15), ("table", "Tavolo:", 10)]):
            ttk.Label(row1, text=label, font=("Arial", 11, "bold")).grid(row=0, column=i*2, sticky="w", padx=(20 if i>0 else 0, 5))
            ttk.Entry(row1, textvariable=self.vars[key], width=width).grid(row=0, column=i*2+1)
        
        btn_frame = ttk.Frame(filter_frame)
        btn_frame.pack(pady=15)
        
        ttk.Button(btn_frame, text="Filtra", command=self.apply_filters, bootstyle="primary").pack(side=LEFT, padx=5, ipady=8)
        ttk.Button(btn_frame, text="Reset", command=self.reset_filters, bootstyle="secondary").pack(side=LEFT, padx=5, ipady=8)
        ttk.Button(btn_frame, text="Esporta CSV", command=self.export_csv, bootstyle="info").pack(side=LEFT, padx=5, ipady=8)
        
        tree_frame = ttk.Frame(self)
        tree_frame.pack(fill=BOTH, expand=True, padx=15, pady=(0,15))
        
        cols = ("timestamp", "receipt_id", "table_number", "item", "qty", "subtotal", "payment_method")
        self.tree = ttk.Treeview(tree_frame, columns=cols, show="headings", bootstyle="primary")
        
        headers = [("Data/Ora", 120), ("ID Scontrino", 100), ("Tavolo", 60), ("Prodotto", 200), ("Qtà", 50), ("Subtotale", 80), ("Pagamento", 100)]
        for (txt, width), col in zip(headers, cols):
            self.tree.heading(col, text=txt)
            self.tree.column(col, width=width, anchor='center' if col in ['table_number', 'qty', 'payment_method'] else ('e' if col == 'subtotal' else 'w'))
        
        self.tree.pack(side=LEFT, fill=BOTH, expand=True)
        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview, bootstyle="round")
        vsb.pack(side=RIGHT, fill=Y)
        self.tree.configure(yscrollcommand=vsb.set)
        
        self.populate_tree(self.all_sales)

    def _load_all_sales(self):
        sales = []
        if not SALES_DIR.exists(): return sales
        for f in sorted(SALES_DIR.glob("*.csv"), reverse=True):
            try:
                with f.open('r', encoding='utf-8') as csvfile:
                    reader = csv.DictReader(csvfile)
                    if reader.fieldnames: sales.extend(list(reader))
            except Exception as e:
                print(f"Errore lettura storico {f.name}: {e}")
        return sales

    def populate_tree(self, data):
        self.tree.delete(*self.tree.get_children())
        for row in data:
            values = [row.get(c, '') for c in self.tree['columns']]
            self.tree.insert("", "end", values=values)

    def apply_filters(self):
        filters = {k: v.get().lower() for k, v in self.vars.items()}
        key_map = {'date': 'timestamp', 'prod': 'item', 'receipt': 'receipt_id', 'table': 'table_number'}
        
        filtered = [s for s in self.all_sales if all(filters[k] in s.get(key_map[k], '').lower() for k in filters)]
        self.populate_tree(filtered)

    def reset_filters(self):
        for v in self.vars.values(): v.set("")
        self.populate_tree(self.all_sales)

    def export_csv(self):
        path = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV files", "*.csv")], title="Salva storico vendite")
        if path:
            try:
                headers = [self.tree.heading(c)['text'] for c in self.tree['columns']]
                data = [self.tree.item(child)["values"] for child in self.tree.get_children()]
                with open(path, 'w', newline='', encoding='utf-8') as f:
                    writer = csv.writer(f)
                    writer.writerow(headers)
                    writer.writerows(data)
                messagebox.showinfo("Successo", f"Storico esportato in {path}")
            except Exception as e: messagebox.showerror("Errore", f"Errore nell'esportazione: {e}")

class TodayOrdersWindow(ttk.Toplevel):
    def __init__(self, master):
        super().__init__(master)
        self.master = master
        self.title("Ordini di oggi (Ristampa)")
        self.geometry("800x600")
        
        frame = ttk.Frame(self, padding=15)
        frame.pack(fill=BOTH, expand=True)
        
        ttk.Label(frame, text="Ordini di oggi", font=("Arial", 16, "bold")).pack(pady=(0,15))
        
        cols = ("receipt_id", "time", "table", "items", "total")
        self.tree = ttk.Treeview(frame, columns=cols, show="headings", height=16, bootstyle="primary")
        
        headers = [("ID", 120), ("Ora", 80), ("Tavolo", 80), ("Articoli", 100), ("Totale", 100)]
        for (txt, width), col in zip(headers, cols):
            self.tree.heading(col, text=txt)
            self.tree.column(col, width=width, anchor='center' if col != 'total' else 'e')
        
        self.tree.pack(fill=BOTH, expand=True, pady=(0,15))
        
        btns = ttk.Frame(frame)
        btns.pack(fill=X)
        
        ttk.Button(btns, text="Ristampa Selezionato", bootstyle="success", command=self.reprint_selected).pack(side=RIGHT, ipady=10, padx=(10,0))
        ttk.Button(btns, text="Aggiorna", bootstyle="info", command=self.refresh_orders).pack(side=RIGHT, ipady=10, padx=(10,0))
        ttk.Button(btns, text="Chiudi", command=self.destroy, bootstyle="secondary").pack(side=RIGHT, ipady=10)
        
        self.refresh_orders()

    def refresh_orders(self):
        for i in self.tree.get_children(): self.tree.delete(i)
        try:
            self.orders = list(self._load_today_grouped().values())
            for order in reversed(self.orders):
                self.tree.insert("", "end", iid=order["receipt_id"], values=(order["receipt_id"], order["time"], order["table_number"], order["items_count"], f"{order['total']:.2f}{CURRENCY}"))
        except FileNotFoundError: self.orders = []
        except Exception as e: messagebox.showerror("Errore", f"Impossibile aggiornare la lista ordini: {e}", parent=self)

    def _load_today_grouped(self):
        path = today_sales_path()
        if not path.exists(): raise FileNotFoundError("File vendite odierno non trovato")
            
        grouped = {}
        with path.open("r", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                rid = row["receipt_id"]
                if rid not in grouped:
                    grouped[rid] = {"receipt_id": rid, "lines": [], "total": 0.0, "time": row["timestamp"][11:16], "items_count": 0, "discount": 0.0, "table_number": row.get("table_number", "")}
                
                if "SCONTO" in row["item"] or "PROMO" in row["item"]:
                    grouped[rid]["discount"] += abs(float(row["subtotal"]))
                else:
                    item_details = next((p for p in self.master.price_items if p["name"] == row["item"]), {"name": row["item"]})
                    grouped[rid]["lines"].append({"item": item_details, "unit": float(row["unit_price"]), "qty": int(float(row["qty"])), "subtotal": float(row["subtotal"])})
                    grouped[rid]["items_count"] += int(float(row["qty"]))
                
                grouped[rid]["total"] += float(row["subtotal"])
        
        return grouped
        
    def reprint_selected(self):
        sel = self.tree.selection()
        if not sel: return
        order = next((o for o in self.orders if o["receipt_id"] == sel[0]), None)
        if order:
            self.master.print_receipt(order["receipt_id"], order["lines"], order["total"], order.get("discount", 0.0), order.get("table_number", ""))

class EditAdvancedOptionsWindow(ttk.Toplevel):
    def __init__(self, master):
        super().__init__(master)
        self.master = master
        self.title("Opzioni Avanzate")
        self.geometry("600x450")
        self.transient(master)
        
        self.settings = master.settings
        
        frame = ttk.Frame(self, padding=20)
        frame.pack(fill=BOTH, expand=True)
        
        print_frame = ttk.LabelFrame(frame, text="Opzioni di Stampa Foglietti/Comande", padding=15)
        print_frame.pack(fill=X, pady=15)
        
        self.var_print_items = ttk.BooleanVar(value=self.settings.get("print_individual_tickets", True))
        ttk.Checkbutton(print_frame, variable=self.var_print_items, text="Stampa un foglietto per ogni articolo").pack(anchor="w", pady=5)
        
        self.var_print_summary = ttk.BooleanVar(value=self.settings.get("print_summary_ticket", True))
        ttk.Checkbutton(print_frame, variable=self.var_print_summary, text="Stampa scontrino riepilogativo finale").pack(anchor="w", pady=5)

        ttk.Separator(print_frame).pack(fill=X, pady=10)

        # --- NUOVA OPZIONE ---
        ticket_mode_frame = ttk.Frame(print_frame)
        ticket_mode_frame.pack(fill=X, pady=5)
        ttk.Label(ticket_mode_frame, text="Modalità Stampa Foglietti:").pack(side=LEFT, anchor='w')
        self.var_ticket_mode = ttk.StringVar(value=self.settings.get("individual_ticket_mode", "per_unit"))
        mode_combo = ttk.Combobox(ticket_mode_frame, textvariable=self.var_ticket_mode, values=["per_unit", "per_line"], state="readonly")
        mode_combo.pack(side=LEFT, padx=10)
        ttk.Label(print_frame, text="per_unit = un foglietto per ogni quantità (3 caffè = 3 foglietti)\nper_line = un foglietto per riga (3 caffè = 1 foglietto con 'x3')", justify=LEFT).pack(anchor='w', pady=(5,0))
        
        manage_frame = ttk.LabelFrame(frame, text="Gestione", padding=15)
        manage_frame.pack(fill=X, pady=(0,15))
        
        self.var_table_mode = ttk.BooleanVar(value=self.settings.get("table_management_enabled", False))
        ttk.Checkbutton(manage_frame, variable=self.var_table_mode, text="Abilita gestione numero tavolo").pack(anchor="w", pady=5)
        
        btn_frame = ttk.Frame(frame)
        btn_frame.pack(fill=X, side=BOTTOM, pady=(20,0))
        
        ttk.Button(btn_frame, text="Salva", command=self.save, bootstyle="success").pack(side=RIGHT, ipady=10, padx=(10,0))
        ttk.Button(btn_frame, text="Annulla", command=self.destroy, bootstyle="secondary").pack(side=RIGHT, ipady=10)

    def save(self):
        self.settings["print_individual_tickets"] = self.var_print_items.get()
        self.settings["print_summary_ticket"] = self.var_print_summary.get()
        self.settings["table_management_enabled"] = self.var_table_mode.get()
        self.settings["individual_ticket_mode"] = self.var_ticket_mode.get()
        self.master.save_settings()
        self.master.toggle_table_management_ui()
        messagebox.showinfo("Successo", "Impostazioni salvate!")
        self.destroy()

class EditTagsWindow(ttk.Toplevel):
    def __init__(self, master):
        super().__init__(master)
        self.master = master
        self.title("Modifica Talloncini Manuali")
        self.geometry("650x550")
        self.transient(master)
        
        self.vars = []
        
        frame = ttk.Frame(self, padding=20)
        frame.pack(fill=BOTH, expand=True)
        
        ttk.Label(frame, text="Configurazione Talloncini Manuali", font=("Arial", 16, "bold")).pack(pady=(0,20))
        
        self.notebook = ttk.Notebook(frame)
        self.notebook.pack(fill=BOTH, expand=True, pady=(0, 20))
        
        templates = master.settings.get("tag_templates", [])
        if not templates: templates = [{"title": "Talloncino 1", "text": "TESTO 1"}]
        for i, template in enumerate(templates):
            self.create_tab(i + 1, template)
        
        tab_btns = ttk.Frame(frame)
        tab_btns.pack(fill=X, pady=(0,15))
        
        ttk.Button(tab_btns, text="Aggiungi Talloncino", command=self.add_empty_template, bootstyle="success-outline").pack(side=LEFT, padx=(0,10), ipady=5)
        ttk.Button(tab_btns, text="Rimuovi Ultimo", command=self.remove_last_template, bootstyle="danger-outline").pack(side=LEFT, ipady=5)
        
        btn_frame = ttk.Frame(frame)
        btn_frame.pack(fill=X)
        
        ttk.Button(btn_frame, text="Salva Modifiche", command=self.save, bootstyle="success").pack(side=RIGHT, ipady=10, padx=(10,0))
        ttk.Button(btn_frame, text="Annulla", command=self.destroy, bootstyle="secondary").pack(side=RIGHT, ipady=10)

    def create_tab(self, index, data):
        tab = ttk.Frame(self.notebook, padding=15)
        self.notebook.add(tab, text=f"Talloncino {index}")
        
        ttk.Label(tab, text="Titolo (nel menu):", font=("Arial", 12, "bold")).pack(anchor="w", pady=(0,5))
        title_var = ttk.StringVar(value=data.get("title", ""))
        ttk.Entry(tab, textvariable=title_var, font=("Arial", 11)).pack(fill=X, pady=(0, 15), ipady=5)
        
        ttk.Label(tab, text="Testo da stampare:", font=("Arial", 12, "bold")).pack(anchor="w", pady=(0,5))
        content_txt = tk.Text(tab, height=8, wrap="word", relief="solid", borderwidth=1, font=("Arial", 11))
        content_txt.pack(fill=BOTH, expand=True, pady=(0,10))
        content_txt.insert("1.0", data.get("text", ""))
        
        self.vars.append({'title': title_var, 'text_widget': content_txt})

    def add_empty_template(self):
        count = len(self.vars) + 1
        template = {"title": f"Nuovo {count}", "text": f"TESTO {count}"}
        self.create_tab(count, template)
        self.notebook.select(len(self.vars)-1)

    def remove_last_template(self):
        if len(self.vars) > 1:
            self.vars.pop()
            self.notebook.forget(self.notebook.tabs()[-1])
        else: messagebox.showwarning("Attenzione", "Devi mantenere almeno un talloncino.")

    def save(self):
        new_templates = [{'title': v['title'].get().strip(), 'text': v['text_widget'].get("1.0", "end-1c").strip()} for v in self.vars if v['title'].get().strip() and v['text_widget'].get("1.0", "end-1c").strip()]
        if not new_templates:
            messagebox.showerror("Errore", "Devi configurare almeno un talloncino valido.")
            return
        
        self.master.settings["tag_templates"] = new_templates
        self.master.save_settings()
        messagebox.showinfo("Successo", f"Salvati {len(new_templates)} talloncini!")
        self.destroy()

class SelectTagToPrintWindow(ttk.Toplevel):
    def __init__(self, master):
        super().__init__(master)
        self.master = master
        self.title("Scegli Talloncino Manuale")
        self.geometry("400x400")
        self.transient(master)
        self.grab_set()
        
        frame = ttk.Frame(self, padding=25)
        frame.pack(fill=BOTH, expand=True)
        
        ttk.Label(frame, text="Quale talloncino stampare?", font=("Arial", 14, "bold")).pack(pady=(0, 20))
        
        for template in master.settings.get("tag_templates", []):
            if template.get('title') and template.get('text'):
                ttk.Button(frame, text=template.get('title'), command=lambda t=template.get('text'): self.print_tag(t), bootstyle="primary").pack(fill=X, pady=6, ipady=12)
        
        qty_frame = ttk.Frame(frame)
        qty_frame.pack(pady=(25,15))
        
        ttk.Label(qty_frame, text="Quantità:", font=("Arial", 12)).pack(side=LEFT, padx=(0,10))
        self.var_qty = ttk.IntVar(value=1)
        ttk.Spinbox(qty_frame, from_=1, to=50, textvariable=self.var_qty, width=8, font=("Arial", 12)).pack(side=LEFT)
        
        ttk.Button(frame, text="Chiudi", command=self.destroy, bootstyle="secondary-outline").pack(side=BOTTOM, pady=(20, 0), ipady=8)

    def print_tag(self, text):
        try:
            quantity = self.var_qty.get()
            if quantity >= 1:
                self.master._execute_print_tag(text, quantity)
                self.destroy()
        except tk.TclError: messagebox.showerror("Errore", "Quantità non valida.")

class ReportWindow(ttk.Toplevel):
    def __init__(self, master, title, text_content):
        super().__init__(master)
        self.title(title)
        self.geometry("650x700")
        self.text_content = text_content
        
        frame = ttk.Frame(self, padding=20)
        frame.pack(fill=BOTH, expand=True)
        
        ttk.Label(frame, text=title, font=("Arial", 16, "bold")).pack(pady=(0,15))
        
        text_frame = ttk.Frame(frame)
        text_frame.pack(fill=BOTH, expand=True)
        
        text = tk.Text(text_frame, wrap="word", font=("Courier", 11), relief="solid", borderwidth=1, bg="white")
        text.pack(side=LEFT, fill=BOTH, expand=True)
        scrollbar = ttk.Scrollbar(text_frame, orient="vertical", command=text.yview)
        scrollbar.pack(side=RIGHT, fill=Y)
        text.configure(yscrollcommand=scrollbar.set)
        
        text.insert("1.0", text_content)
        text.config(state="disabled")
        
        btn_frame = ttk.Frame(frame)
        btn_frame.pack(fill=X, pady=(20,0))
        
        ttk.Button(btn_frame, text="Salva su File...", command=self.save_report, bootstyle="primary").pack(side=LEFT, ipady=8)
        ttk.Button(btn_frame, text="Stampa", command=self.print_report, bootstyle="info").pack(side=LEFT, padx=10, ipady=8)
        ttk.Button(btn_frame, text="Chiudi", command=self.destroy, bootstyle="secondary").pack(side=RIGHT, ipady=8)

    def save_report(self):
        path = filedialog.asksaveasfilename(defaultextension=".txt", initialfile=f"report-{datetime.now().strftime('%Y%m%d')}.txt", parent=self)
        if path:
            try:
                Path(path).write_text(self.text_content, encoding="utf-8")
                messagebox.showinfo("Successo", f"Report salvato in:\n{path}", parent=self)
            except Exception as e: messagebox.showerror("Errore", f"Impossibile salvare il file.\n{e}", parent=self)

    def print_report(self):
        tmp = WRITABLE_DIR / "report_temp.txt"
        try:
            tmp.write_text(self.text_content, encoding="utf-8")
            self.master._print_file_to_system_printer(tmp)
            messagebox.showinfo("Stampa", "Report inviato alla stampante.", parent=self)
        except Exception as e: messagebox.showerror("Errore Stampa", f"Errore durante la stampa: {e}", parent=self)

class AdvancedPriceListEditor(ttk.Toplevel):
    def __init__(self, master: StandFacileApp):
        super().__init__(master)
        self.master = master
        self.title("Gestione Listino Avanzata")
        self.geometry("1200x700")
        self.transient(master)
        self.grab_set()

        self.current_products = [dict(p) for p in master.price_items]

        frame = ttk.Frame(self, padding=20)
        frame.pack(fill=BOTH, expand=True)
        frame.rowconfigure(1, weight=1)
        frame.columnconfigure(0, weight=1)

        btn_frame = ttk.Frame(frame)
        btn_frame.grid(row=0, column=0, sticky="ew", pady=(0, 15))
        ttk.Button(btn_frame, text="Aggiungi Prodotto", command=self.add_product, bootstyle="success").pack(side=LEFT, padx=5, ipady=8)
        ttk.Button(btn_frame, text="Modifica Selezionato", command=self.edit_product, bootstyle="info").pack(side=LEFT, padx=5, ipady=8)
        ttk.Button(btn_frame, text="Rimuovi Selezionato", command=self.remove_product, bootstyle="danger").pack(side=LEFT, padx=5, ipady=8)

        tree_frame = ttk.Frame(frame)
        tree_frame.grid(row=1, column=0, sticky="nsew")
        tree_frame.rowconfigure(0, weight=1)
        tree_frame.columnconfigure(0, weight=1)
        
        cols = ("name", "price", "category", "color", "advanced")
        self.tree = ttk.Treeview(tree_frame, columns=cols, show="headings")
        self.tree.grid(row=0, column=0, sticky="nsew")

        headers = [("Nome Prodotto", 300), ("Prezzo", 100), ("Categoria", 150), ("Colore Tasto", 120), ("Stampe Extra", 150)]
        for (txt, width), col in zip(headers, cols):
            self.tree.heading(col, text=txt)
            self.tree.column(col, width=width, anchor='center' if col in ['color', 'advanced'] else ('e' if col == 'price' else 'w'))

        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        vsb.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.tag_configure('has_color', background='#e0f7fa')

        bottom_frame = ttk.Frame(frame)
        bottom_frame.grid(row=2, column=0, sticky="e", pady=(15, 0))
        ttk.Button(bottom_frame, text="Salva e Chiudi", command=self.save_and_close, bootstyle="primary").pack(side=LEFT, padx=5, ipady=10)
        ttk.Button(bottom_frame, text="Annulla", command=self.destroy, bootstyle="secondary").pack(side=LEFT, ipady=10)

        self.populate_tree()

    def populate_tree(self):
        self.tree.delete(*self.tree.get_children())
        self.current_products.sort(key=lambda p: p.get('name', '').lower())
        for i, product in enumerate(self.current_products):
            try: adv_val = "Sì" if json.loads(product.get("advanced_print", "[]")) else "No"
            except: adv_val = "Errore"
            self.tree.insert("", "end", iid=i, values=(
                product.get("name", ""), money(product.get("price", 0.0)), product.get("category", ""),
                product.get("button_color") or "Default", adv_val
            ), tags=('has_color',) if product.get("button_color") else ())
    
    def add_product(self):
        editor = ProductEditDialog(self, product={}, title="Aggiungi Nuovo Prodotto")
        if editor.result:
            self.current_products.append(editor.result)
            self.populate_tree()

    def edit_product(self):
        sel = self.tree.selection()
        if not sel: return
        product_to_edit = self.current_products[int(sel[0])]
        editor = ProductEditDialog(self, product=product_to_edit, title=f"Modifica: {product_to_edit.get('name')}")
        if editor.result:
            self.current_products[int(sel[0])] = editor.result
            self.populate_tree()

    def remove_product(self):
        sel = self.tree.selection()
        if not sel: return
        name = self.current_products[int(sel[0])].get("name")
        if messagebox.askyesno("Conferma Rimozione", f"Rimuovere il prodotto '{name}'?", parent=self):
            del self.current_products[int(sel[0])]
            self.populate_tree()

    def save_and_close(self):
        # --- CORREZIONE QUI ---
        self.master.price_items = self.current_products
        self.master.save_price_list()
        self.master._update_categories_combo()
        self.master._apply_filter()
        messagebox.showinfo("Successo", "Listino salvato.", parent=self.master)
        self.destroy()

class ProductEditDialog(simpledialog.Dialog):
    def __init__(self, parent, product: Dict, title: str):
        self.product = dict(product)
        self.advanced_print_rules = []
        try: self.advanced_print_rules = json.loads(self.product.get("advanced_print", "[]"))
        except (json.JSONDecodeError, TypeError): pass
        super().__init__(parent, title)
    
    def body(self, master):
        master.columnconfigure(1, weight=1)

        self.vars = {
            "name": ttk.StringVar(value=self.product.get("name", "")),
            "price": ttk.DoubleVar(value=self.product.get("price", 0.0)),
            "category": ttk.StringVar(value=self.product.get("category", "Vari")),
            "ticket_text": ttk.StringVar(value=self.product.get("ticket_text", "")),
            "color": ttk.StringVar(value=self.product.get("button_color", ""))
        }

        ttk.Label(master, text="Nome Prodotto:").grid(row=0, column=0, sticky="w", pady=5)
        ttk.Entry(master, textvariable=self.vars['name'], width=40).grid(row=0, column=1, sticky="ew")
        ttk.Label(master, text="Prezzo:").grid(row=1, column=0, sticky="w", pady=5)
        ttk.Spinbox(master, from_=0, to=999, increment=0.5, textvariable=self.vars['price'], width=15).grid(row=1, column=1, sticky="w")
        ttk.Label(master, text="Categoria:").grid(row=2, column=0, sticky="w", pady=5)
        ttk.Entry(master, textvariable=self.vars['category']).grid(row=2, column=1, sticky="ew")
        ttk.Label(master, text="Testo Foglietto:").grid(row=3, column=0, sticky="w", pady=5)
        ttk.Entry(master, textvariable=self.vars['ticket_text']).grid(row=3, column=1, sticky="ew")
        
        ttk.Label(master, text="Colore Tasto:").grid(row=4, column=0, sticky="w", pady=5)
        cf = ttk.Frame(master)
        cf.grid(row=4, column=1, sticky="w")
        self.color_preview = ttk.Label(cf, text="      ", background=self.vars['color'].get() or "white", relief="solid", borderwidth=1)
        self.color_preview.pack(side=LEFT, padx=5)
        ttk.Button(cf, text="Scegli", command=self.choose_color).pack(side=LEFT, padx=5)
        ttk.Button(cf, text="Reset", command=self.reset_color).pack(side=LEFT)
        
        adv_frame = ttk.LabelFrame(master, text="Stampe Extra Personalizzate", padding=10)
        adv_frame.grid(row=5, column=0, columnspan=2, sticky="ew", pady=15)
        adv_frame.columnconfigure(0, weight=1)
        
        self.adv_tree = ttk.Treeview(adv_frame, columns=("text", "copies"), show="headings", height=4)
        self.adv_tree.grid(row=0, column=0, sticky="ew")
        self.adv_tree.heading("text", text="Testo")
        self.adv_tree.heading("copies", text="Copie")
        self.adv_tree.column("copies", width=100, anchor="center")
        self.populate_adv_tree()

        adv_btn = ttk.Frame(adv_frame)
        adv_btn.grid(row=1, column=0, sticky="w", pady=5)
        ttk.Button(adv_btn, text="Aggiungi", command=self.add_adv_rule).pack(side=LEFT, padx=5)
        ttk.Button(adv_btn, text="Rimuovi", command=self.remove_adv_rule).pack(side=LEFT)

        return master

    def choose_color(self):
        color = colorchooser.askcolor(title="Scegli un colore", parent=self)
        if color and color[1]:
            self.vars['color'].set(color[1])
            self.color_preview.config(background=color[1])

    def reset_color(self):
        self.vars['color'].set("")
        self.color_preview.config(background="white")

    def populate_adv_tree(self):
        self.adv_tree.delete(*self.adv_tree.get_children())
        for i, rule in enumerate(self.advanced_print_rules):
            self.adv_tree.insert("", "end", iid=i, values=(rule.get("text"), rule.get("copies")))

    def add_adv_rule(self):
        text = simpledialog.askstring("Nuova Regola", "Testo da stampare:", parent=self)
        if not text: return
        copies = simpledialog.askinteger("Nuova Regola", "Numero copie:", parent=self, initialvalue=1, minvalue=1)
        if copies:
            self.advanced_print_rules.append({"text": text, "copies": copies})
            self.populate_adv_tree()

    def remove_adv_rule(self):
        sel = self.adv_tree.selection()
        if sel:
            del self.advanced_print_rules[int(sel[0])]
            self.populate_adv_tree()

    def apply(self):
        name = self.vars['name'].get().strip()
        if not name:
            messagebox.showerror("Errore", "Il nome non può essere vuoto.", parent=self)
            self.result = None
            return
            
        try: price = float(self.vars['price'].get())
        except ValueError:
            messagebox.showerror("Errore", "Prezzo non valido.", parent=self)
            self.result = None
            return

        self.result = {k: v.get().strip() if isinstance(v, ttk.StringVar) else v.get() for k, v in self.vars.items()}
        self.result["advanced_print"] = json.dumps(self.advanced_print_rules)

# ---------- NUOVE FINESTRE PER GESTIONE STAMPANTI ----------
class PrinterManagementWindow(ttk.Toplevel):
    def __init__(self, master):
        super().__init__(master)
        self.master = master
        self.title("Gestione Stampanti")
        self.geometry("900x600")
        self.transient(master)
        self.grab_set()

        self.current_printers = [dict(p) for p in master.settings.get("printers", [])]

        frame = ttk.Frame(self, padding=20)
        frame.pack(fill=BOTH, expand=True)
        frame.rowconfigure(1, weight=1)
        frame.columnconfigure(0, weight=1)

        btn_frame = ttk.Frame(frame)
        btn_frame.grid(row=0, column=0, sticky="ew", pady=(0, 15))
        ttk.Button(btn_frame, text="Aggiungi Stampante", command=self.add_printer, bootstyle="success").pack(side=LEFT, padx=5, ipady=8)
        ttk.Button(btn_frame, text="Modifica Selezionata", command=self.edit_printer, bootstyle="info").pack(side=LEFT, padx=5, ipady=8)
        ttk.Button(btn_frame, text="Rimuovi Selezionata", command=self.remove_printer, bootstyle="danger").pack(side=LEFT, padx=5, ipady=8)

        tree_frame = ttk.Frame(frame)
        tree_frame.grid(row=1, column=0, sticky="nsew")
        tree_frame.rowconfigure(0, weight=1)
        tree_frame.columnconfigure(0, weight=1)
        
        cols = ("name", "type", "summary", "departments")
        self.tree = ttk.Treeview(tree_frame, columns=cols, show="headings")
        self.tree.grid(row=0, column=0, sticky="nsew")

        headers = [("Nome", 200), ("Tipo", 100), ("Stampa Riepilogo", 150), ("Reparti Associati", 350)]
        for (txt, width), col in zip(headers, cols):
            self.tree.heading(col, text=txt)
            self.tree.column(col, width=width)

        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        vsb.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=vsb.set)

        bottom_frame = ttk.Frame(frame)
        bottom_frame.grid(row=2, column=0, sticky="e", pady=(15, 0))
        ttk.Button(bottom_frame, text="Salva e Chiudi", command=self.save_and_close, bootstyle="primary").pack(side=LEFT, padx=5, ipady=10)
        ttk.Button(bottom_frame, text="Annulla", command=self.destroy, bootstyle="secondary").pack(side=LEFT, ipady=10)

        self.populate_tree()

    def populate_tree(self):
        self.tree.delete(*self.tree.get_children())
        for i, printer in enumerate(self.current_printers):
            depts = printer.get('departments', [])
            dept_str = ", ".join(depts) if depts else "Tutti"
            self.tree.insert("", "end", iid=i, values=(
                printer.get("name", "Senza nome"), 
                printer.get("config", {}).get("type", "N/D"),
                "Sì" if printer.get("is_summary_printer") else "No",
                dept_str
            ))
    
    def add_printer(self):
        all_cats = sorted({str(i.get("category","")) for i in self.master.price_items if i.get("category","")})
        editor = PrinterEditDialog(self, printer_data={}, all_categories=all_cats, title="Aggiungi Nuova Stampante")
        if editor.result:
            self.current_printers.append(editor.result)
            self.populate_tree()

    def edit_printer(self):
        sel = self.tree.selection()
        if not sel: return
        printer_to_edit = self.current_printers[int(sel[0])]
        all_cats = sorted({str(i.get("category","")) for i in self.master.price_items if i.get("category","")})
        editor = PrinterEditDialog(self, printer_data=printer_to_edit, all_categories=all_cats, title=f"Modifica Stampante")
        if editor.result:
            self.current_printers[int(sel[0])] = editor.result
            self.populate_tree()

    def remove_printer(self):
        sel = self.tree.selection()
        if not sel: return
        name = self.current_printers[int(sel[0])].get("name")
        if messagebox.askyesno("Conferma", f"Rimuovere la stampante '{name}'?", parent=self):
            del self.current_printers[int(sel[0])]
            self.populate_tree()

    def save_and_close(self):
        self.master.settings["printers"] = self.current_printers
        self.master.save_settings()
        messagebox.showinfo("Successo", "Configurazione stampanti salvata.", parent=self.master)
        self.destroy()

class PrinterEditDialog(simpledialog.Dialog):
    def __init__(self, parent, printer_data, all_categories, title):
        self.printer = dict(printer_data)
        self.all_categories = all_categories
        super().__init__(parent, title)

    def body(self, master):
        self.vars = {
            "name": ttk.StringVar(value=self.printer.get("name", "")),
            "is_summary": ttk.BooleanVar(value=self.printer.get("is_summary_printer", False)),
            "type": ttk.StringVar(value=self.printer.get("config", {}).get("type", "standard")),
            "usb_vendor": ttk.StringVar(value=self.printer.get("config", {}).get("usb_vendor_id", "0x04b8")),
            "usb_product": ttk.StringVar(value=self.printer.get("config", {}).get("usb_product_id", "0x0e28")),
            "network_ip": ttk.StringVar(value=self.printer.get("config", {}).get("network_ip", "192.168.1.100")),
        }
        self.vars["type"].trace_add("write", self.toggle_fields)
        
        # General
        ttk.Label(master, text="Nome Stampante:").grid(row=0, column=0, sticky="w", pady=5, padx=5)
        ttk.Entry(master, textvariable=self.vars["name"], width=40).grid(row=0, column=1, sticky="ew", pady=5, padx=5)
        ttk.Checkbutton(master, text="Usa per scontrino riepilogativo", variable=self.vars["is_summary"]).grid(row=1, column=1, sticky="w", pady=5, padx=5)
        
        # Type
        type_frame = ttk.LabelFrame(master, text="Tipo Stampante", padding=10)
        type_frame.grid(row=2, column=0, columnspan=2, sticky="ew", pady=10, padx=5)
        for value, text in [("standard", "Standard (di Sistema)"), ("usb", "USB (ESC/POS)"), ("network", "Network (ESC/POS)")]:
            ttk.Radiobutton(type_frame, text=text, value=value, variable=self.vars["type"]).pack(anchor="w", pady=2)
            
        # Config Frames
        self.usb_frame = ttk.LabelFrame(master, text="Configurazione USB", padding=10)
        self.usb_frame.grid(row=3, column=0, columnspan=2, sticky="ew", pady=5, padx=5)
        ttk.Label(self.usb_frame, text="Vendor ID (hex):").pack(anchor="w")
        ttk.Entry(self.usb_frame, textvariable=self.vars["usb_vendor"]).pack(fill=X, pady=2)
        ttk.Label(self.usb_frame, text="Product ID (hex):").pack(anchor="w")
        ttk.Entry(self.usb_frame, textvariable=self.vars["usb_product"]).pack(fill=X, pady=2)
        
        self.network_frame = ttk.LabelFrame(master, text="Configurazione Network", padding=10)
        self.network_frame.grid(row=4, column=0, columnspan=2, sticky="ew", pady=5, padx=5)
        ttk.Label(self.network_frame, text="Indirizzo IP:").pack(anchor="w")
        ttk.Entry(self.network_frame, textvariable=self.vars["network_ip"]).pack(fill=X, pady=2)
        
        # Departments
        depts_frame = ttk.LabelFrame(master, text="Reparti/Categorie gestite da questa stampante", padding=10)
        depts_frame.grid(row=5, column=0, columnspan=2, sticky="ew", pady=10, padx=5)
        ttk.Label(depts_frame, text="(Se non selezioni nulla, la stampante gestirà tutti i reparti non specificati altrove)", wraplength=400).pack(anchor="w", pady=(0,10))
        
        self.dept_vars = {}
        selected_depts = self.printer.get("departments", [])
        for cat in self.all_categories:
            var = ttk.BooleanVar(value=cat in selected_depts)
            self.dept_vars[cat] = var
            ttk.Checkbutton(depts_frame, text=cat, variable=var).pack(anchor="w")

        self.toggle_fields()
        return master

    def toggle_fields(self, *args):
        ptype = self.vars["type"].get()
        self.usb_frame.grid_remove()
        self.network_frame.grid_remove()
        if ptype == "usb": self.usb_frame.grid()
        elif ptype == "network": self.network_frame.grid()

    def apply(self):
        name = self.vars["name"].get().strip()
        if not name:
            messagebox.showerror("Errore", "Il nome della stampante non può essere vuoto.", parent=self)
            self.result = None
            return
        
        self.result = {
            "name": name,
            "is_summary_printer": self.vars["is_summary"].get(),
            "departments": [cat for cat, var in self.dept_vars.items() if var.get()],
            "config": {
                "type": self.vars["type"].get(),
                "usb_vendor_id": self.vars["usb_vendor"].get(),
                "usb_product_id": self.vars["usb_product"].get(),
                "network_ip": self.vars["network_ip"].get(),
            }
        }
# ---------- Main ----------
if __name__ == "__main__":
    app = StandFacileApp()
    app.mainloop()