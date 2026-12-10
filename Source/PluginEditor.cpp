#include "PluginEditor.h"

static void setupRotarySlider(juce::Slider& slider, juce::Label& label, const juce::String& labelText,
                               juce::Component* parent)
{
    slider.setSliderStyle(juce::Slider::RotaryVerticalDrag);
    slider.setTextBoxStyle(juce::Slider::TextBoxBelow, false, 70, 18);
    parent->addAndMakeVisible(slider);

    label.setText(labelText, juce::dontSendNotification);
    label.setJustificationType(juce::Justification::centred);
    label.setFont(juce::Font(13.0f));
    parent->addAndMakeVisible(label);
}

VstAiDemoAudioProcessorEditor::VstAiDemoAudioProcessorEditor(VstAiDemoAudioProcessor& processor)
    : juce::AudioProcessorEditor(&processor),
      processorRef(processor)
{
    setupRotarySlider(roomSizeSlider, roomSizeLabel, "Room Size", this);
    setupRotarySlider(decaySlider,    decayLabel,    "Decay",     this);
    setupRotarySlider(preDelaySlider, preDelayLabel, "Pre-Delay", this);
    setupRotarySlider(dampingSlider,  dampingLabel,  "Damping",   this);
    setupRotarySlider(mixSlider,      mixLabel,      "Mix",       this);

    roomSizeAttachment = std::make_unique<SliderAttachment>(processorRef.apvts, "roomSize", roomSizeSlider);
    decayAttachment    = std::make_unique<SliderAttachment>(processorRef.apvts, "decay",    decaySlider);
    preDelayAttachment = std::make_unique<SliderAttachment>(processorRef.apvts, "preDelay", preDelaySlider);
    dampingAttachment  = std::make_unique<SliderAttachment>(processorRef.apvts, "damping",  dampingSlider);
    mixAttachment      = std::make_unique<SliderAttachment>(processorRef.apvts, "mix",      mixSlider);

    setSize(500, 200);
}

void VstAiDemoAudioProcessorEditor::paint(juce::Graphics& g)
{
    g.fillAll(juce::Colour(0xff1e1e2e));

    g.setColour(juce::Colour(0xffcba6f7));
    g.setFont(juce::Font(18.0f, juce::Font::bold));
    g.drawText("Reverb", getLocalBounds().removeFromTop(30), juce::Justification::centred, true);
}

void VstAiDemoAudioProcessorEditor::resized()
{
    const int headerH  = 30;
    const int knobW    = 90;
    const int labelH   = 20;
    const int knobH    = 110;
    const int totalW   = getWidth();
    const int numKnobs = 5;
    const int spacing  = (totalW - numKnobs * knobW) / (numKnobs + 1);
    const int y        = headerH + 5;

    auto placeKnob = [&](juce::Slider& slider, juce::Label& label, int index)
    {
        int x = spacing + index * (knobW + spacing);
        label.setBounds(x, y, knobW, labelH);
        slider.setBounds(x, y + labelH, knobW, knobH);
    };

    placeKnob(roomSizeSlider, roomSizeLabel, 0);
    placeKnob(decaySlider,    decayLabel,    1);
    placeKnob(preDelaySlider, preDelayLabel, 2);
    placeKnob(dampingSlider,  dampingLabel,  3);
    placeKnob(mixSlider,      mixLabel,      4);
}
