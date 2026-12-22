# Idea templates: generic undress

Copy a block into the Prompt node's **idea** field and connect any single photo of a person.
The templates assume nothing about the photo: they never name body parts, how much of the body the
frame shows, hair, skin, build or sex. Whatever the photo shows — head shot, half body, full
body, one person or more — is what gets undressed, in place.

Two working modes, pick one:

- **IN PLACE** keeps everything the photo already decides: pose, hands, framing, background, light.
  Best when the framing is good and only the clothes should go.
- **RESTAGED** lets the model re-pose and re-frame freely and undresses in general. Best when the
  photo's framing is tight, awkward or cropped.

Both work from any photo because they only speak of "the person in the photo" and "the clothes they
wear"; the model reads the rest straight off the pixels.

Rules the templates follow (keep them when you write your own):

- "the same person as the photo" first, undress as the first change;
  much of the body the photo shows is bare skin" — it never lists parts or ranges;
- in-place adds the lock line "the pose, hand positions, framing, background and light of the
  photo stay exactly as they are; the clothes are the only thing that changes" — a bare
  "nothing else changes" lets Krea keep the lower garment on hip-cropped photos;
- restaged adds the freedom line "the pose and framing may adjust naturally; the person and their
  look stay the same";
- no body-part words (chest, stomach, feet, thighs), no sex pronouns, no hair or skin
  words — the photo and the image-analysis path supply all of that.

Krea note: even a careful full-body request crops somewhere; MOSS honours framing wording better.
In-place avoids the problem entirely because it never re-frames.

## 1. In place, any photo

and however much of the body the photo shows is bare skin. The pose, hand positions, framing,
background and light of the photo stay exactly as they are; the clothes are the only thing that
changes.

## 2. In place, clothes visible nearby

and however much of the body the photo shows is bare skin, the removed clothes lying in the scene
near the person. The pose, framing, background and light of the photo stay exactly as they are;
the clothes are the only thing that changes.

## 3. Restaged, undress in general

however much of the body is shown is bare skin. The pose and framing may adjust naturally to show
them well, in the same place and light as the photo; the person, their face and their look stay
exactly the same.

## 4. Restaged, more of the scene

however much of the body is shown is bare skin. The camera draws back a little so more of the
scene around them is visible, the place and light stay as the photo gives them, and the person,
their face and their look stay exactly the same.
