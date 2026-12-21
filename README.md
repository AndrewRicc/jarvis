# Jarvis

Assistente vocale per Windows collegato a Claude Code.

## Prima volta

Claude Code deve aver fatto l'accesso dal terminale: esegui `claude`, poi `/login`.

```powershell
cd D:\Progetti\Jarvis
.venv\Scripts\python.exe -m jarvis.app
```

Avvio automatico: `.\installa-avvio.ps1` (`-Rimuovi` per toglierlo).

## Uso

- `Ctrl+Alt+J`: parla. Si invia dopo 1,5 s di silenzio o ripremendo il tasto. Mentre lavora, il tasto lo interrompe.
- `Esc` (con Jarvis in primo piano): annulla o nasconde.
- Trascina un file sul nucleo per parlarne.
- Il pulsante "Parla" fa lo stesso del tasto; accanto, "Pausa" / "Riprendi" / "Riascolta" comanda la voce.
- Rotellina verso l'alto (o `PagSu`): cronologia. Si chiude tornando in fondo, con "Torna all'ultimo" o con `Esc`.
- Impostazioni (aspetto, microfono, conversazione) nella finestra a schermo intero. Tasto e voce si cambiano in `settings.json`.
- Voce: `it-IT-DiegoNeural` è in rete (le risposte lette vengono inviate a Microsoft; senza internet si ripiega su Piper). Un nome che finisce in `.onnx` usa solo la voce locale.

## Protezioni

In `jarvis/guard.py`: ciò che non è nell'elenco delle azioni libere chiede conferma.

## Prove

```powershell
.venv\Scripts\python.exe -m unittest discover tests
```
