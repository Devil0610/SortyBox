; Inno Setup - Windows-Installer fuer SortyBox (Assistent mit Sorty, Deutsch + Englisch, barrierefrei: nur Standard-Steuerelemente,
; vollstaendig per Tastatur bedienbar). Aufruf: iscc packaging\sortybox.iss (nach pyinstaller)
; Autor: Tim Detlefsen, Kontakt: timdetlefsen23@gmail.com

[Setup]
AppId={{6F2B8C1E-4D3A-4B7E-9A55-5057B0A5E001}
AppName=SortyBox
AppVersion=1.3.0
AppVerName=SortyBox 1.3.0
AppPublisher=Tim Detlefsen
AppPublisherURL=https://github.com/Devil0610/SortyBox
AppSupportURL=https://github.com/Devil0610/SortyBox/issues
AppUpdatesURL=https://github.com/Devil0610/SortyBox/releases
AppComments=Kontakt: timdetlefsen23@gmail.com
AppCopyright=Copyright (C) Tim Detlefsen und die Community (MIT-Lizenz)
VersionInfoVersion=1.3.0.0
VersionInfoCompany=Tim Detlefsen
VersionInfoDescription=SortyBox Setup
DefaultDirName={autopf}\SortyBox
DefaultGroupName=SortyBox
OutputDir=..\dist
OutputBaseFilename=SortyBox-Setup-1.3.0
SetupIconFile=..\assets\sortybox.ico
UninstallDisplayIcon={app}\SortyBox.exe
UninstallDisplayName=SortyBox
LicenseFile=..\LICENSE
WizardStyle=modern
WizardSizePercent=110,110
WizardImageFile=art\wizard_164.bmp,art\wizard_328.bmp
WizardSmallImageFile=art\small_55.bmp,art\small_110.bmp
Compression=lzma2
SolidCompression=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
ShowLanguageDialog=auto

[Languages]
Name: "german"; MessagesFile: "compiler:Languages\German.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Messages]
german.WelcomeLabel1=Hallo, ich bin Sorty!
german.WelcomeLabel2=Ich helfe Ihnen jetzt, [name/ver] zu installieren.%n%nSortyBox sortiert Bilder, Musik, Videos, Formulare, Installer, Dateien und ganze Ordner. Es löscht nichts, alles lässt sich rückgängig machen.%n%nKlicken Sie auf "Weiter". Sie können jederzeit mit "Abbrechen" aufhören.
english.WelcomeLabel1=Hi, I am Sorty!
english.WelcomeLabel2=I will help you install [name/ver] now.%n%nSortyBox sorts images, music, videos, forms, installers, files and whole folders. It deletes nothing, and everything can be undone.%n%nClick "Next". You can stop at any time with "Cancel".
german.FinishedHeadingLabel=Fertig, das war's schon!
english.FinishedHeadingLabel=All done!
german.FinishedLabel=SortyBox ist installiert. Ihre sortierten Dateien und das Protokoll bleiben auch beim Deinstallieren erhalten.%n%nViel Freude beim Sortieren, wünscht Sorty!
english.FinishedLabel=SortyBox is installed. Your sorted files and the journal stay in place, even if you uninstall.%n%nHave fun sorting, says Sorty!

[CustomMessages]
german.SortyTitle=Das ist Sorty
german.SortySub=Ihr Helfer beim Sortieren
german.SortyIntro=Ich bin Sorty, das Maskottchen von SortyBox.%n%nSo arbeitet SortyBox:%n  1. Sie wählen Ordner und was sortiert werden soll.%n  2. Sie sehen eine Vorschau, es passiert noch nichts.%n  3. Erst dann wird sortiert. Müll kommt in den Ordner "Mülleimer", nichts wird gelöscht.%n  4. Jeder Lauf lässt sich rückgängig machen.%n%nSortyBox arbeitet komplett offline. Es ist freie Software, erstellt für und zukünftig mit der Community von Tim Detlefsen.%n%nKontakt: timdetlefsen23@gmail.com
german.TipLicense=Sorty: Das ist die MIT-Lizenz. Sie dürfen SortyBox frei nutzen, weitergeben und verbessern.
german.TipDir=Sorty: Hier wird das Programm installiert. Die Voreinstellung passt fast immer, einfach auf "Weiter" klicken.
german.TipGroup=Sorty: So heißt der Eintrag im Startmenü. Sie können den Namen ändern oder das Häkchen unten setzen, um keinen anzulegen.
german.TipTasks=Sorty: Hier wählen Sie, ob SortyBox ein Symbol auf dem Desktop bekommt. Das erleichtert das Starten.
german.TipReady=Sorty: Fast geschafft! Prüfen Sie kurz die Angaben. Mit "Installieren" geht es los.
german.TipInstalling=Sorty: Ich kopiere die Dateien. Das dauert nur einen Moment.
english.SortyTitle=This is Sorty
english.SortySub=Your helper for sorting
english.SortyIntro=I am Sorty, the mascot of SortyBox.%n%nHow SortyBox works:%n  1. You choose folders and what should be sorted.%n  2. You see a preview, nothing happens yet.%n  3. Only then is anything sorted. Junk goes to a folder called "Mülleimer", nothing is deleted.%n  4. Every run can be undone.%n%nSortyBox works completely offline. It is free software, made for and, in the future, with the community by Tim Detlefsen.%n%nContact: timdetlefsen23@gmail.com
english.TipLicense=Sorty: This is the MIT licence. You may use, share and improve SortyBox freely.
english.TipDir=Sorty: This is where the program is installed. The default almost always fits, just click "Next".
english.TipGroup=Sorty: This is the name of the Start menu entry. You can change it or tick the box below to skip it.
english.TipTasks=Sorty: Choose here whether SortyBox gets an icon on the desktop. It makes starting easier.
english.TipReady=Sorty: Almost there! Check the details briefly. "Install" starts the installation.
english.TipInstalling=Sorty: I am copying the files. This only takes a moment.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\SortyBox.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "art\sorty_welcome.bmp"; Flags: dontcopy

[Icons]
Name: "{group}\SortyBox"; Filename: "{app}\SortyBox.exe"
Name: "{group}\{cm:UninstallProgram,SortyBox}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\SortyBox"; Filename: "{app}\SortyBox.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\SortyBox.exe"; Description: "{cm:LaunchProgram,SortyBox}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\SortyBox.exe"; Flags: nowait; Check: WizardSilent

[Code]
var
  SortyPage: TWizardPage;
  SortyImg: TBitmapImage;
  SortyText: TNewStaticText;

procedure InitializeWizard;
begin
  { Kopfzeile in Landesblau mit weisser Schrift (Kontrast > 9:1) }
  WizardForm.MainPanel.Color := $913D0B;
  WizardForm.PageNameLabel.Font.Color := clWhite;
  WizardForm.PageDescriptionLabel.Font.Color := clWhite;

  { Seite, auf der sich Sorty vorstellt }
  SortyPage := CreateCustomPage(wpWelcome, CustomMessage('SortyTitle'), CustomMessage('SortySub'));
  ExtractTemporaryFile('sorty_welcome.bmp');
  SortyImg := TBitmapImage.Create(SortyPage);
  SortyImg.Parent := SortyPage.Surface;
  SortyImg.Stretch := True;
  SortyImg.Left := 0;
  SortyImg.Top := 0;
  SortyImg.Width := ScaleX(96);
  SortyImg.Height := ScaleY(96);
  SortyImg.Bitmap.LoadFromFile(ExpandConstant('{tmp}\sorty_welcome.bmp'));
  SortyText := TNewStaticText.Create(SortyPage);
  SortyText.Parent := SortyPage.Surface;
  SortyText.AutoSize := False;
  SortyText.WordWrap := True;
  SortyText.Left := ScaleX(112);
  SortyText.Top := 0;
  SortyText.Width := SortyPage.SurfaceWidth - ScaleX(112);
  SortyText.Height := SortyPage.SurfaceHeight;
  SortyText.Caption := CustomMessage('SortyIntro');
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  { Sorty erklaert jede Seite in einem Satz }
  case CurPageID of
    wpLicense: WizardForm.PageDescriptionLabel.Caption := CustomMessage('TipLicense');
    wpSelectDir: WizardForm.PageDescriptionLabel.Caption := CustomMessage('TipDir');
    wpSelectProgramGroup: WizardForm.PageDescriptionLabel.Caption := CustomMessage('TipGroup');
    wpSelectTasks: WizardForm.PageDescriptionLabel.Caption := CustomMessage('TipTasks');
    wpReady: WizardForm.PageDescriptionLabel.Caption := CustomMessage('TipReady');
    wpInstalling: WizardForm.PageDescriptionLabel.Caption := CustomMessage('TipInstalling');
  end;
end;
