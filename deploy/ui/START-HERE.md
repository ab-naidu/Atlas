# Atlas Caliper interactive sample

1. Extract the whole ZIP into a new local folder. Keep the files together.
2. Use Python 3.11 or 3.12. Open Atlas.py with Python or run `python Atlas.py` from this folder. On Windows with multiple versions installed, use `py -3.12 Atlas.py`. The bundled dependencies need no separate installation.
3. The default browser opens a private address on this computer. If it does not open, copy the address printed in the terminal. Keep the terminal running.
4. Choose **Unit mismatch**. The issued value is 10 cm. Four 2.5 m sections require 1,000 cm, so the check holds with a difference of −990 cm.
5. Change the issued value to 1000 and choose **Run check**. Review the evidence and export the sample record if needed. Try changing the section count and repeat.
6. Stop with Ctrl+C in the terminal. Closing the browser alone leaves the local process running.

Only synthetic numeric inputs belong here. No API keys, Docker, Hugging Face access, sign-in or internet connection are required. The browser sends three numbers to a verifier on the same computer. The verifier uses temporary CSV files and a fixed plan. Normal requests clean up the temporary files. Browser history and any downloads are yours to manage.

This sample exercises one calculation. It cannot approve engineering work or run the six-role competition workflow. Do not expose it on a public network or use it to handle customer files. Obtain releases from a trusted source and verify the ZIP digest before running code.
