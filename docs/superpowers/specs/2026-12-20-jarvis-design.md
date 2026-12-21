# Jarvis AI: specifica

20 dicembre 2026. Stato: da approvare.

Le righe marcate **(scelta mia)** non sono state discusse: controllale.

## A cosa serve

Un assistente sul PC che ricorda Jarvis di Iron Man: gli parli, lui capisce, fa le cose sul computer al posto tuo usando Claude Code e ti risponde a voce, in italiano.

Esempi: "analizziamo questo file", "aiutami a fare questa cosa", "apri queste cose".

## Il giro di una richiesta

1. Accendi il PC: Jarvis parte da solo, a schermo intero, e saluta.
2. Premi il tasto e parli. Il testo compare mentre parli.
3. La richiesta parte quando smetti di parlare (1,5 s di silenzio) o ripremi il tasto. Esc annulla. **(scelta mia)**
4. La richiesta va a Claude Code, con le istruzioni che lo fanno comportare da Jarvis.
5. Jarvis risponde a voce e per iscritto, e agisce sul PC.

Tasto: `Ctrl+Alt+J`, modificabile. **(scelta mia)**

"Questo file" è il file selezionato in Esplora file, oppure quello che trascini su Jarvis. Se non c'è, chiede quale. **(scelta mia)**

## Aspetto

Riferimento: `.superpowers/brainstorm/1667-1797764923/content/layout-v3.html`.

| Momento | Forma |
|---|---|
| Avvio e conversazione | nucleo a schermo intero |
| Azione sul PC (Claude usa uno strumento) | barra in basso |
| Richiesta di conferma | barra con i pulsanti |

- Stile: Reattore di default; Ologramma e Plancia di comando nelle impostazioni. La Plancia mostra processore, memoria, disco, ora e registro delle richieste, con dati veri.
- Colore: ciano di default; ambra e rosso nelle impostazioni. **(l'abbinamento di ambra e rosso è mio)**
- Dopo 30 s di inattività, o con Esc, Jarvis si riduce a icona vicino all'orologio; il tasto lo richiama. **(scelta mia)**
- Animazioni ridotte se Windows lo richiede.

## Protezioni

**(scelta mia: è la parte da leggere con più attenzione)**

Senza chiedere:

- leggere e cercare file, cercare sul web;
- aprire programmi installati, cartelle, documenti e siti senza parametri nell'indirizzo.

Chiede conferma:

- creare, modificare, spostare o cancellare file;
- eseguire qualsiasi comando di terminale;
- aprire script, installatori o programmi fuori dalle cartelle dei programmi installati, e indirizzi con parametri;
- leggere file che contengono password o chiavi;
- ogni strumento non elencato sopra.

La conferma dice in italiano cosa sta per succedere e su cosa, e mostra il comando esatto. Si risponde con i pulsanti o a voce ("sì" / "no"). Qualsiasi altra risposta, o 30 s di silenzio, vale no.

Il controllo è codice del programma, eseguito prima di ogni strumento. Non dipende dal fatto che il modello obbedisca alle istruzioni. Il testo trovato in file e pagine web è trattato come dato, mai come ordine.

## Voce

- Piper con `it_IT-riccardo-x_low` (già installato, `parla.py`). Il file della voce è un'impostazione, così una voce addestrata la sostituisce senza altre modifiche.
- Legge le risposte brevi per intero; di quelle lunghe legge l'inizio e lascia il resto a schermo. Non legge codice né percorsi. **(scelta mia)**
- Premere il tasto mentre parla lo interrompe.

## Come è fatto

**(scelte mie)**

- Python 3.10, un solo programma.
- Interfaccia: `pywebview`, che usa il motore di Edge già presente in Windows e riusa la grafica delle bozze.
- Trascrizione sul PC con `faster-whisper`, modello `small` in italiano. L'audio non lascia il computer. Il testo parziale si aggiorna circa ogni secondo.
- Claude Code tramite `claude-agent-sdk`, con l'accesso già configurato sul PC. Non carica le tue impostazioni, plugin e `CLAUDE.md` personali, così il comportamento è prevedibile. Le istruzioni di Jarvis stanno in un file di testo modificabile.
- Una conversazione continua finché Jarvis è aperto; "nuova conversazione" la azzera.
- Avvio automatico con un collegamento nella cartella Esecuzione automatica.

Memoria: il vincolo è consumare poco. La voce misura 153 MB. Trascrizione, interfaccia e Claude Code vanno misurati; l'obiettivo è restare sotto 1,5 GB di RAM in tutto.

Rischi da provare per primi:

1. il passaggio da schermo intero a barra, fluido, con `pywebview` su Windows;
2. qualità e memoria della trascrizione; se `small` non basta o pesa troppo si cambia modello;
3. il controllo delle conferme collegato all'SDK.

## Errori

Jarvis dice e scrive cosa è successo e cosa fare: microfono assente o muto, niente di comprensibile, Claude Code non autenticato, senza rete o oltre il limite del piano.

## Verifiche

- Prove automatiche sulle protezioni: ogni voce delle due liste, più comandi che cercano di aggirarle.
- Prova a mano dei tre esempi iniziali, da accensione del PC a risposta.

## Fuori da questa versione

Attivazione dicendo "Jarvis", voce addestrata sul doppiatore, controllo di mouse e tastiera dentro le app, vista dello schermo, uso da telefono.
