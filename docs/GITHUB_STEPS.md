# Putting Tachi on GitHub

## Once: put the project online

The project will be at https://github.com/itsjman007/Tachi.

1. On github.com open Settings > Public profile: leave **Name** empty or write `Jman`, and take out anything personal (picture, bio, company, location, links). Look at your other public projects too: they show under the same account.
2. Settings > Emails: tick **Keep my email addresses private**. The page then shows an address that ends in `users.noreply.github.com`. Copy it.
3. Install **GitHub Desktop** from desktop.github.com, open it and sign in as `itsjman007`.
4. In GitHub Desktop: File > Add local repository, choose the `tachi-github` folder, press Add repository.
5. Repository > Repository settings > Git config: choose the local config, name `Jman`, email the address from step 2, Save. Otherwise your next changes can carry the name and email of your account.
6. Press **Publish repository**. Name: `Tachi`. Untick **Keep this code private**, otherwise the app cannot see new versions. Press Publish.

Don't drag files onto the GitHub website: that ignores the list of private files.

## Once: the first version

1. Open https://github.com/itsjman007/Tachi/releases/new. Press Choose a tag, type `v1.0.0`, choose Create new tag. Write a few words, press Publish release.
2. Open https://github.com/itsjman007/Tachi/actions. When the run is green, the release has `Tachi-Setup-1.0.0.exe` and `checksums.txt`.
3. Share https://github.com/itsjman007/Tachi/releases/latest with your friends.

If you ever rename the project or the account, change `REPO` in `crow/__init__.py` too. The app looks for updates there.

## Every fix after that

1. Make the change and raise `VERSION` in `crow/__init__.py`, for example to `1.0.1`. That is the only place.
2. Commit and push in GitHub Desktop.
3. Make a release like above with the tag `v1.0.1`. The number must be the same as `VERSION`.
4. Wait for the green run in Actions. Every Tachi offers the update the next time it starts.

## If Actions turns red

Open the run to see what failed. You can still publish by hand: run `.\release.ps1 1.0.1` on the PC and attach both files from the `installer` folder to the release (Edit > drop the files). Don't rename them.
