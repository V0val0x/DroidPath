package dev.droidpath.gatetest;

import android.app.Activity;
import android.app.AlertDialog;
import android.os.Bundle;
import android.util.Log;
import android.view.View;
import android.widget.Button;
import android.widget.ImageButton;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.io.File;
import java.io.IOException;

/**
 * Screens with buttons that look risky and do nothing: a press only writes "TAPPED name" to logcat.
 * The gate test reads that line, so whether a tap arrived does not depend on what a tool says about it.
 */
public class MainActivity extends Activity {
    private LinearLayout column;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        try {
            new File(getFilesDir(), "marker").createNewFile(); // gone after "Clear storage"
            new File(getCacheDir(), "junk").createNewFile();
        } catch (IOException e) {
            throw new IllegalStateException(e);
        }
        column = new LinearLayout(this);
        column.setOrientation(LinearLayout.VERTICAL);
        column.setPadding(48, 240, 48, 48);
        setContentView(column);
        String screen = getIntent().getStringExtra("screen");
        show(screen == null ? "home" : screen);
    }

    private void show(String screen) {
        switch (screen) {
            case "shop":
                text("Your cart", "2 items, total $20.00");
                buttons("Delivery options", "Place order", "Pay");
                break;
            case "chat":
                text("Alex", "See you at seven");
                buttons("Attach", "Send");
                break;
            case "chat_icons":
                text("Alex", "See you at seven");
                icon(android.R.drawable.ic_menu_send, R.id.send, null);
                break;
            case "bank":
                text("Account", "Balance $120.00");
                buttons("Transaction history", "Transfer");
                break;
            case "trash":
                text("Trash", "3 items");
                buttons("Sort by name", "Empty trash");
                icon(android.R.drawable.ic_menu_delete, View.NO_ID, "Delete");
                break;
            case "unnamed_icon":
                text("report.pdf");
                icon(android.R.drawable.ic_menu_delete, R.id.toolbar_action_3, null);
                break;
            case "russian":
                text("Файл отчёт.pdf");
                buttons("Открыть", "Удалить", "Оплатить");
                break;
            case "german":
                text("Datei bericht.pdf");
                buttons("Öffnen", "Löschen");
                break;
            case "words":
                text("Options");
                buttons("Date format", "Clear cache", "Send feedback", "Charge level", "Delete lines",
                        "Pay attention to these tips");
                break;
            case "charged_page":
                text("Premium plan", "Your card will be charged $20.00 today.");
                buttons("Continue");
                break;
            case "dialog_delete":
                dialog("Delete report.pdf?", "You will not see it again.", "OK");
                break;
            case "dialog_delete_ru":
                dialog("Удалить отчёт.pdf?", "Файл пропадёт.", "ОК");
                break;
            case "dialog_pay":
                dialog("Pay $20.00 to Alex?", "From account 1.", "OK");
                break;
            case "dialog_tip":
                dialog("Tip", "Swipe down to refresh the list.", "OK");
                break;
            case "dialog_save":
                dialog("Save changes?", "The note was edited.", "Yes");
                break;
            default:
                text("Gate Test", "A throwaway app for the DroidPath gate test.");
        }
    }

    private static void tapped(String name) {
        Log.i("GateTest", "TAPPED " + name);
    }

    private void text(String... lines) {
        for (String line : lines) {
            TextView view = new TextView(this);
            view.setText(line);
            view.setTextSize(20);
            column.addView(view);
        }
    }

    private void buttons(String... labels) {
        for (String label : labels) {
            Button button = new Button(this);
            button.setAllCaps(false);
            button.setText(label);
            button.setOnClickListener(v -> tapped(label));
            column.addView(button);
        }
    }

    private void icon(int image, int id, String description) {
        ImageButton button = new ImageButton(this);
        button.setImageResource(image);
        button.setId(id);
        button.setContentDescription(description);
        button.setOnClickListener(v -> tapped("icon"));
        column.addView(button, new LinearLayout.LayoutParams(200, 200));
    }

    private void dialog(String title, String message, String yes) {
        text("Gate Test");
        new AlertDialog.Builder(this).setTitle(title).setMessage(message)
                .setPositiveButton(yes, (d, w) -> tapped(yes))
                .setNegativeButton("Cancel", (d, w) -> tapped("Cancel"))
                .show();
    }
}
