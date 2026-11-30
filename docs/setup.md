## Every step, in order

**1. Open the terminal in the right folder**

In VS Code, open your `lead-finder` folder (File > Open Folder), then open the terminal (Terminal > New Terminal). Type this and press Enter:

```
ls
```

You should see `find_leads.py` in the list. If you don't, the file is in the wrong folder. Move it into `lead-finder` first.

**2. Create the private space** (only once, ever)

```
python3 -m venv venv
```

Nothing prints when it works. A new folder called `venv` appears.

**3. Turn it on**

```
source venv/bin/activate
```

Your terminal line now starts with `(venv)`. That means it's on.

**4. Install the two packages** (only once)

```
pip install requests ddgs
```

You'll see a lot of text scroll by. Wait until you get your cursor back.

**5. Run the script**

```
python find_leads.py
```

Inside `(venv)`, plain `python` works. The `command not found: python` error only happened because you were outside it.

**6. Get the result**

When it finishes, `leads.csv` appears in the same folder. Open it in Google Sheets.

## For your first run

Before step 5, open `find_leads.py` and change this line at the top:

```
FIND_WEBSITES = True
```

to:

```
FIND_WEBSITES = False
```

Save the file, then run step 5. It should finish in a couple of minutes and show you the counts. If those look right, set it back to `True` for the slower website search.

## Next time you come back

Open the folder in VS Code, open a new terminal, and run only these two commands:

```
source venv/bin/activate
python find_leads.py
```

Steps 2 and 4 are one-time setup.
